"""Consultas diretas aos dados estruturados (calendário, horários e contatos).

Lê os arquivos gerados pelo Integrante 01 em `data/structured/`:
    calendario.json  -> eventos (feriados, etapas, férias...) dos níveis superior e técnico
    horarios.json    -> grade semanal de Ciência da Computação (por turma) e turnos dos cursos
    contatos.json    -> contatos institucionais de setores

Estas respostas NÃO usam a LLM: são buscas exatas nos arquivos.
Regra de ouro: se o dado não está na base oficial, a resposta DIZ ISSO,
em vez de inventar ou devolver um registro qualquer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from query_router.datas import NOMES_DIAS, descrever_data
from query_router.normalizacao import contem_termo, normalizar

PASTA_PADRAO = Path(__file__).resolve().parent.parent / "data" / "structured"

DURACAO_AULA = timedelta(minutes=50)  # cada horário da grade é uma aula de 50 min
NOME_TURNO = {"manha": "manhã", "tarde": "tarde", "noite": "noite"}
DIA_GRADE = {  # como o dia aparece na grade -> índice (segunda = 0)
    "segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6,
}
ROMANOS = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}
ORDINAIS = {
    "primeiro": 1, "segundo": 2, "terceiro": 3, "quarto": 4, "quinto": 5,
    "sexto": 6, "setimo": 7, "oitavo": 8, "nono": 9, "decimo": 10,
}
CATEGORIAS_SEM_AULA = {"feriado", "ferias"}
OUTROS_CURSOS = {  # termo na pergunta -> trecho do nome do curso em turnos_cursos
    "eletrica": "eletrica",
    "edificacoes": "edificacoes",
    "tecnico em informatica": "informatica",
    "informatica integrado": "informatica",
}
PALAVRAS_VAZIAS = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na", "nos", "nas",
    "um", "uma", "para", "pra", "por", "com", "que", "qual", "quais", "quando", "quanto",
    "como", "onde", "quem", "e", "eh", "sao", "vai", "ter", "tem", "ha", "acontece",
    "acontecem", "data", "datas", "dia", "dias", "ocorre", "ocorrem", "sera", "comeca",
    "comecam", "termina", "terminam", "curso", "cursos", "campus", "imperatriz", "ifma",
    "previsto", "previstos", "prevista", "previstas", "calendario", "proximo", "proxima",
    "2026", "semestre", "aulas", "aula",
}


@dataclass
class RespostaConsulta:
    texto: str
    fontes: list[dict] = field(default_factory=list)  # {"documento", "pagina", "categoria"}
    dados: list[dict] = field(default_factory=list)
    turma: str | None = None
    pedido_esclarecimento: str | None = None


def _ler_json(caminho: Path) -> dict:
    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo {caminho} não encontrado. Ele é gerado pelo Integrante 01 "
            "(branch feature/document-loader), em data/structured/."
        )
    with caminho.open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def _fonte(item: dict, categoria: str) -> dict:
    fonte = item.get("fonte") or {}
    return {
        "documento": fonte.get("documento", "documento não informado"),
        "pagina": fonte.get("pagina"),
        "categoria": categoria,
    }


def _sem_repetir(fontes: list[dict]) -> list[dict]:
    vistas, unicas = set(), []
    for f in fontes:
        chave = (f["documento"], f["pagina"])
        if chave not in vistas:
            vistas.add(chave)
            unicas.append(f)
    return unicas


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _palavras(texto: str) -> set[str]:
    """Palavras importantes de um texto (sem palavras vazias)."""
    return {p for p in re.findall(r"[a-z0-9]+", normalizar(texto)) if p not in PALAVRAS_VAZIAS}


def _combina(palavra: str, palavras_titulo: set[str]) -> bool:
    """Compara palavras tolerando plural: "feriados" combina com "feriado"."""
    raiz = palavra[:6] if len(palavra) >= 6 else palavra
    return any(t == palavra or (len(raiz) >= 5 and t.startswith(raiz)) for t in palavras_titulo)


# ----------------------------------------------------------------------
# Estruturas internas
# ----------------------------------------------------------------------
@dataclass
class Evento:
    inicio: date
    fim: date
    titulo: str
    categoria: str
    nivel: str
    fonte: dict
    revisao_manual: bool

    def periodo(self) -> str:
        if self.inicio == self.fim:
            return _data_br(self.inicio)
        return f"{_data_br(self.inicio)} a {_data_br(self.fim)}"

    def descrever(self) -> str:
        aviso = " (data provável, a confirmar)" if self.revisao_manual else ""
        return f"{self.periodo()}: {self.titulo}{aviso}"


@dataclass
class Semestre:
    codigo: str  # ex.: "2026.2"
    inicio: date
    fim: date
    fim_aulas: date | None  # término da última etapa (depois disso: reposição/avaliação final)


@dataclass
class BlocoAula:
    """Aulas seguidas da mesma disciplina juntadas em um bloco (18:10–20:40)."""

    turma: str
    dia: int
    inicio: str | None  # None quando a grade só diz "Manhã"
    fim: str | None
    turno: str
    disciplina: str
    docente: str

    def descrever(self, com_turma: bool = False) -> str:
        horario = f"{self.inicio}–{self.fim}" if self.inicio else NOME_TURNO[self.turno]
        docente = self.docente if self.docente and self.docente != "Não informado" else "docente não informado"
        turma = f"[{self.turma}] " if com_turma else ""
        return f"- {turma}{horario}: {self.disciplina} ({docente})"


def _turno_do_horario(horario: str) -> str:
    texto = normalizar(horario)
    if texto in NOME_TURNO or texto in ("manha", "tarde", "noite"):
        return texto
    hora = int(horario.split(":")[0])
    return "manha" if hora < 12 else ("tarde" if hora < 18 else "noite")


# ----------------------------------------------------------------------
# Base estruturada
# ----------------------------------------------------------------------
class BaseEstruturada:
    """Carrega os três arquivos JSON e responde perguntas sobre eles."""

    def __init__(self, pasta: Path | str = PASTA_PADRAO) -> None:
        pasta = Path(pasta)
        self.calendario = _ler_json(pasta / "calendario.json")
        self.horarios = _ler_json(pasta / "horarios.json")
        self.contatos = _ler_json(pasta / "contatos.json")

        self.eventos = [
            Evento(
                inicio=date.fromisoformat(e["data_inicio"]),
                fim=date.fromisoformat(e["data_fim"]),
                titulo=e["titulo"],
                categoria=e["categoria"],
                nivel=e.get("nivel", "superior"),
                fonte=_fonte(e, "calendario"),
                revisao_manual=bool(e.get("revisao_manual")),
            )
            for e in self.calendario.get("eventos", [])
        ]
        self.eventos.sort(key=lambda e: (e.inicio, e.fim))
        self.semestres = self._montar_semestres()

        grade = (self.horarios.get("grades_semanais") or [{}])[0]
        self.grade_info = {k: v for k, v in grade.items() if k != "aulas"}
        self.fonte_grade = _fonte(grade, "horarios")
        self.blocos = self._montar_blocos(grade.get("aulas", []))
        self.turmas = sorted({b.turma for b in self.blocos}, key=self._ordem_turma)

    # ------------------------------------------------------------------
    # Montagem
    # ------------------------------------------------------------------
    def _montar_semestres(self) -> list[Semestre]:
        """Descobre início, fim das aulas e fim de cada semestre (nível superior)."""
        inicios, fins, fins_aulas = {}, {}, {}
        for e in self.eventos:
            if e.nivel != "superior":
                continue
            codigo = re.search(r"20\d\d\.\d", e.titulo)
            if not codigo:
                continue
            titulo = normalizar(e.titulo)
            if e.categoria == "inicio_periodo" and "semestre letivo" in titulo:
                inicios[codigo.group(0)] = e.inicio
            elif e.categoria == "fim_periodo" and "semestre" in titulo:
                fins[codigo.group(0)] = e.fim
            elif e.categoria == "fim_periodo" and "etapa" in titulo:
                atual = fins_aulas.get(codigo.group(0))
                fins_aulas[codigo.group(0)] = max(atual, e.fim) if atual else e.fim
        return [
            Semestre(cod, inicios[cod], fins[cod], fins_aulas.get(cod))
            for cod in sorted(inicios)
            if cod in fins
        ]

    def _montar_blocos(self, aulas: list[dict]) -> list[BlocoAula]:
        """Junta horários seguidos da mesma disciplina em um único bloco."""
        blocos: list[BlocoAula] = []
        for aula in aulas:
            dia = DIA_GRADE.get(normalizar(aula["dia"]).split("-")[0])
            if dia is None:
                continue
            horario = aula["horario"]
            tem_hora = ":" in horario
            inicio = horario if tem_hora else None
            fim = (
                (datetime.strptime(horario, "%H:%M") + DURACAO_AULA).strftime("%H:%M")
                if tem_hora
                else None
            )
            anterior = blocos[-1] if blocos else None
            continua = (
                anterior is not None
                and tem_hora
                and anterior.fim is not None
                and anterior.turma == aula["turma"]
                and anterior.dia == dia
                and anterior.disciplina == aula["disciplina"]
                and datetime.strptime(horario, "%H:%M") - datetime.strptime(anterior.fim, "%H:%M")
                <= timedelta(minutes=20)
            )
            if continua:
                anterior.fim = fim
            else:
                blocos.append(
                    BlocoAula(
                        turma=aula["turma"],
                        dia=dia,
                        inicio=inicio,
                        fim=fim,
                        turno=_turno_do_horario(horario),
                        disciplina=aula["disciplina"],
                        docente=aula.get("docente", ""),
                    )
                )
        return blocos

    @staticmethod
    def _ordem_turma(turma: str) -> int:
        romano = turma.split()[-1]
        inverso = {v: k for k, v in ROMANOS.items()}
        return inverso.get(romano, 99)

    # ------------------------------------------------------------------
    # Ajudantes de interpretação
    # ------------------------------------------------------------------
    @staticmethod
    def nivel_da_pergunta(pergunta: str) -> str:
        texto = normalizar(pergunta)
        tecnicos = ("tecnico", "tecnicos", "integrado", "subsequente", "bimestre", "proeja")
        return "tecnico" if any(contem_termo(texto, t) for t in tecnicos) else "superior"

    def turma_citada(self, pergunta: str) -> tuple[str | None, int | None]:
        """Descobre o período citado. Retorna (turma_na_grade, numero_do_periodo).

        Aceita "C.C V", "CC V", "5º período", "5o periodo", "quinto período", "período 5".
        Se o período foi citado mas não existe na grade, retorna (None, numero).
        """
        texto = normalizar(pergunta)
        numero = None
        romano = re.search(r"\bc\s?\.?\s?c\s+(i{1,3}|iv|v|vi{0,3}|ix|x)\b", texto)
        if romano:
            numero = {v.lower(): k for k, v in ROMANOS.items()}.get(romano.group(1))
        if numero is None:
            digito = re.search(r"\b(\d{1,2})\s?(?:o|a|º|ª)?\s?(?:periodo|semestre)\b", texto)
            digito = digito or re.search(r"\bperiodo (\d{1,2})\b", texto)
            if digito:
                numero = int(digito.group(1))
        if numero is None:
            for palavra, valor in ORDINAIS.items():
                if contem_termo(texto, f"{palavra} periodo"):
                    numero = valor
                    break
        if numero is None:
            return None, None
        alvo = f"C.C {ROMANOS.get(numero, '')}"
        return (alvo if alvo in self.turmas else None), numero

    def disciplina_citada(self, pergunta: str) -> str | None:
        """Descobre se a pergunta cita uma disciplina da grade.

        Aceita o nome como está na grade, a sigla ("IA") ou a primeira palavra,
        quando ela identifica uma única disciplina ("Algoritmos", "Redes").
        """
        texto = normalizar(pergunta)
        disciplinas = sorted({b.disciplina for b in self.blocos})
        for nome in disciplinas:
            if contem_termo(texto, nome):
                return nome
        for nome in disciplinas:
            palavras = [p for p in re.findall(r"[a-z]+", normalizar(nome)) if len(p) > 2]
            sigla = "".join(p[0] for p in palavras)
            if len(sigla) >= 2 and contem_termo(texto, sigla):
                return nome
        for nome in disciplinas:
            primeira = re.findall(r"[a-z]+", normalizar(nome))[0]
            mesmas = [d for d in disciplinas if re.findall(r"[a-z]+", normalizar(d))[0] == primeira]
            if len(primeira) >= 4 and len(mesmas) == 1 and (
                contem_termo(texto, primeira) or contem_termo(texto, primeira + "s")
            ):
                return nome
        return None

    def docente_citado(self, pergunta: str) -> str | None:
        texto = normalizar(pergunta)
        for docente in sorted({b.docente for b in self.blocos}, key=len, reverse=True):
            if docente and docente != "Não informado" and contem_termo(texto, docente):
                return docente
        return None

    def outro_curso_citado(self, pergunta: str) -> dict | None:
        texto = normalizar(pergunta)
        for termo, trecho in OUTROS_CURSOS.items():
            if contem_termo(texto, termo):
                for curso in self.horarios.get("turnos_cursos", []):
                    if trecho in normalizar(curso["curso"]):
                        return curso
        return None

    # ------------------------------------------------------------------
    # Calendário
    # ------------------------------------------------------------------
    def eventos_no_dia(self, dia: date, nivel: str = "superior") -> list[Evento]:
        return [e for e in self.eventos if e.nivel == nivel and e.inicio <= dia <= e.fim]

    def eh_dia_letivo(self, dia: date, nivel: str = "superior") -> tuple[bool, str]:
        """Retorna (tem_aula, motivo). Por enquanto, a regra do semestre vale para o nível superior."""
        if not self.eventos or dia.year not in {e.inicio.year for e in self.eventos}:
            return False, f"o calendário oficial na base não cobre o ano de {dia.year}"

        for e in self.eventos_no_dia(dia, nivel):
            if e.categoria in CATEGORIAS_SEM_AULA:
                return False, f"{e.categoria}: {e.titulo}"
            if e.categoria == "ponto_facultativo":
                return False, f"ponto facultativo ({e.titulo}); confirme com a coordenação"

        if nivel == "superior":
            semestre = next((s for s in self.semestres if s.inicio <= dia <= s.fim), None)
            if semestre is None:
                return False, "a data está fora dos semestres letivos do calendário"
            if semestre.fim_aulas and dia > semestre.fim_aulas:
                return False, (
                    f"as aulas regulares do semestre {semestre.codigo} terminaram em "
                    f"{_data_br(semestre.fim_aulas)} (período de reposição e avaliação final)"
                )

        if dia.weekday() == 6:
            return False, "domingo não é dia letivo"
        if dia.weekday() == 5:
            return False, "sábado não aparece como dia letivo no calendário da base"
        return True, "é dia letivo"

    def consultar_calendario(self, dia: date, hoje: date, pergunta: str = "") -> RespostaConsulta:
        nivel = self.nivel_da_pergunta(pergunta)
        tem_aula, motivo = self.eh_dia_letivo(dia, nivel)
        quando = descrever_data(dia, hoje)
        texto = (
            f"Sim, {quando} tem aula ({motivo})."
            if tem_aula
            else f"Não, {quando} não tem aula: {motivo}."
        )
        if nivel == "tecnico":
            texto += " (Considerando o calendário do ensino técnico.)"

        eventos = self.eventos_no_dia(dia, nivel)
        avisos = [e for e in eventos if e.categoria not in CATEGORIAS_SEM_AULA | {"ponto_facultativo"}]
        for e in avisos:
            texto += f"\nNesse dia: {e.titulo}."

        fontes = [e.fonte for e in eventos] or [self._fonte_calendario(nivel, dia)]
        return RespostaConsulta(
            texto,
            _sem_repetir(fontes),
            [{"data": dia.isoformat(), "dia_letivo": tem_aula, "motivo": motivo, "nivel": nivel}],
        )

    def _fonte_calendario(self, nivel: str, dia: date) -> dict:
        """Fonte padrão: o evento mais próximo da data no mesmo nível."""
        candidatos = [e for e in self.eventos if e.nivel == nivel] or self.eventos
        if not candidatos:
            return {"documento": "calendario.json", "pagina": None, "categoria": "calendario"}
        mais_proximo = min(candidatos, key=lambda e: abs((e.inicio - dia).days))
        return mais_proximo.fonte

    def consultar_periodo(
        self, inicio: date, fim: date, hoje: date, turma: str | None = None, listar_aulas: bool = False
    ) -> RespostaConsulta:
        """Mostra, dia a dia, se tem aula (e quais aulas, se `listar_aulas`)."""
        linhas, dados = [], []
        dia = inicio
        while dia <= fim:
            tem_aula, motivo = self.eh_dia_letivo(dia)
            rotulo = f"{NOMES_DIAS[dia.weekday()]} ({dia.strftime('%d/%m')})"
            if not tem_aula:
                linhas.append(f"{rotulo}: sem aula ({motivo})")
            elif listar_aulas:
                blocos = self.blocos_do_dia(dia.weekday(), turma=turma)
                linhas.append(f"{rotulo}:" if blocos else f"{rotulo}: sem aulas na grade")
                linhas.extend("   " + b.descrever(com_turma=turma is None)[2:] for b in blocos)
            else:
                linhas.append(f"{rotulo}: tem aula")
            dados.append({"data": dia.isoformat(), "dia_letivo": tem_aula, "motivo": motivo})
            dia += timedelta(days=1)

        texto = f"De {inicio.strftime('%d/%m')} a {_data_br(fim)}:\n" + "\n".join(linhas)
        fontes = [self._fonte_calendario("superior", inicio)]
        if listar_aulas:
            texto += "\n" + self._aviso_grade()
            fontes.append(self.fonte_grade)
        return RespostaConsulta(texto, _sem_repetir(fontes), dados, turma=turma)

    def consultar_eventos(self, pergunta: str, hoje: date) -> RespostaConsulta:
        """Responde "Quando é o recesso?", "Quais os feriados?", "Quando é o SEMIC?"."""
        nivel = self.nivel_da_pergunta(pergunta)
        texto_pergunta = normalizar(pergunta)
        palavras = _palavras(pergunta) - {"tecnico", "tecnicos", "superior", "graduacao"}

        # Ano/semestre que não existe na base (ex.: "2027.1") -> não inventar
        codigo = re.search(r"\b(20\d\d)(?:\.(\d))?\b", texto_pergunta)
        if codigo and int(codigo.group(1)) not in {e.inicio.year for e in self.eventos}:
            return RespostaConsulta(
                f"Não encontrei informações de {codigo.group(0)} no calendário oficial da base. "
                f"A base tem apenas o calendário de {', '.join(sorted({str(e.inicio.year) for e in self.eventos}))}.",
                [self._fonte_calendario(nivel, hoje)],
            )

        candidatos = [e for e in self.eventos if e.nivel == nivel]
        encontrados = [
            e
            for e in candidatos
            if any(_combina(p, _palavras(e.titulo) | {e.categoria}) for p in palavras)
        ]
        so_futuros = any(contem_termo(texto_pergunta, t) for t in ("proximo", "proxima", "proximos", "proximas"))
        if so_futuros:
            encontrados = [e for e in encontrados if e.fim >= hoje]

        if not encontrados:
            return RespostaConsulta(
                "Não encontrei esse evento no calendário oficial da base. "
                "Tente usar o nome do evento (ex.: feriado, férias, reposição, SEMIC, matrícula).",
                [self._fonte_calendario(nivel, hoje)],
            )

        # "Próximo feriado" -> só os 3 próximos. Senão, mostra todos (até 15).
        encontrados = encontrados[:3] if so_futuros else encontrados[:15]

        titulo = "Calendário do ensino técnico" if nivel == "tecnico" else "Calendário acadêmico (superior)"
        texto = f"{titulo}:\n" + "\n".join(f"- {e.descrever()}" for e in encontrados)
        return RespostaConsulta(
            texto,
            _sem_repetir([e.fonte for e in encontrados]),
            [
                {"titulo": e.titulo, "inicio": e.inicio.isoformat(), "fim": e.fim.isoformat(), "categoria": e.categoria}
                for e in encontrados
            ],
        )

    # ------------------------------------------------------------------
    # Horários
    # ------------------------------------------------------------------
    def blocos_do_dia(
        self, dia_semana: int, turma: str | None = None, turno: str | None = None
    ) -> list[BlocoAula]:
        blocos = [
            b
            for b in self.blocos
            if b.dia == dia_semana
            and (turma is None or b.turma == turma)
            and (turno is None or b.turno == turno)
        ]
        return sorted(blocos, key=lambda b: (self._ordem_turma(b.turma), b.inicio or "00:00"))

    def _aviso_grade(self) -> str:
        semestre = self.grade_info.get("semestre_referencia", "?")
        return f"Atenção: a grade da base é de {semestre} e pode estar desatualizada."

    def _resposta_sem_grade(self, numero: int | None, curso: dict | None) -> RespostaConsulta:
        if curso is not None:
            texto = (
                f"O curso {curso['curso']} funciona no turno: {curso['turno']}. "
                "A base oficial não tem a grade semanal detalhada (disciplinas, dias e professores) "
                "desse curso; só Ciência da Computação tem grade."
            )
            return RespostaConsulta(texto, [_fonte(curso, "horarios")])
        disponiveis = ", ".join(self.turmas)
        texto = (
            f"Não encontrei a grade do {numero}º período na base oficial. "
            f"Turmas de Ciência da Computação com grade: {disponiveis}."
        )
        return RespostaConsulta(texto, [self.fonte_grade])

    def consultar_horario(
        self,
        dia: date,
        turno: str | None,
        hoje: date,
        pergunta: str = "",
        disciplina: str | None = None,
    ) -> RespostaConsulta:
        curso = self.outro_curso_citado(pergunta)
        turma, numero = self.turma_citada(pergunta)
        if curso is not None or (numero is not None and turma is None):
            return self._resposta_sem_grade(numero, curso)

        quando = descrever_data(dia, hoje)
        trecho_turno = f" ({NOME_TURNO[turno]})" if turno else ""
        trecho_turma = f" da turma {turma}" if turma else ""
        blocos = self.blocos_do_dia(dia.weekday(), turma=turma, turno=turno)
        if disciplina:
            blocos = [b for b in blocos if b.disciplina == disciplina]

        if blocos:
            texto = f"Aulas{trecho_turma} {quando}{trecho_turno}:\n" + "\n".join(
                b.descrever(com_turma=turma is None) for b in blocos
            )
            if turma is None and len({b.turma for b in blocos}) > 1:
                texto += "\nDica: informe seu período (ex.: \"5º período\") para ver só a sua turma."
        else:
            texto = f"Não há aulas{trecho_turma} na grade da base para {quando}{trecho_turno}."
            if turma:
                dias = sorted({b.dia for b in self.blocos if b.turma == turma})
                if len(dias) < 5:
                    nomes = ", ".join(NOMES_DIAS[d] for d in dias)
                    texto += f"\nObservação: a base só tem aulas da turma {turma} em: {nomes} (grade incompleta)."

        tem_aula, motivo = self.eh_dia_letivo(dia)
        if blocos and not tem_aula:
            texto += f"\nAtenção: nessa data não haverá aula, pois {motivo}."
        texto += "\n" + self._aviso_grade()

        fontes = [self.fonte_grade, self._fonte_calendario("superior", dia)]
        dados = [b.__dict__ for b in blocos]
        return RespostaConsulta(texto, _sem_repetir(fontes), dados, turma=turma)

    def consultar_grade_turma(self, turma: str) -> RespostaConsulta:
        """"Quais aulas o 1º período tem?" sem dia -> a semana inteira da turma."""
        linhas = []
        for dia in range(7):
            blocos = self.blocos_do_dia(dia, turma=turma)
            if blocos:
                linhas.append(f"{NOMES_DIAS[dia]}:")
                linhas.extend("   " + b.descrever()[2:] for b in blocos)
        texto = f"Grade semanal da turma {turma}:\n" + "\n".join(linhas) + "\n" + self._aviso_grade()
        dados = [b.__dict__ for b in self.blocos if b.turma == turma]
        return RespostaConsulta(texto, [self.fonte_grade], dados, turma=turma)

    def consultar_disciplina(self, disciplina: str) -> RespostaConsulta:
        """"Quem dá aula de Algoritmos?" / "Que dia é a aula de IA?"."""
        blocos = sorted(
            (b for b in self.blocos if b.disciplina == disciplina),
            key=lambda b: (b.dia, b.inicio or ""),
        )
        linhas = [
            f"- {NOMES_DIAS[b.dia]}, {b.inicio}–{b.fim}: {b.docente} [{b.turma}]"
            if b.inicio
            else f"- {NOMES_DIAS[b.dia]} ({NOME_TURNO[b.turno]}): {b.docente} [{b.turma}]"
            for b in blocos
        ]
        texto = f"Aulas de {disciplina}:\n" + "\n".join(linhas) + "\n" + self._aviso_grade()
        return RespostaConsulta(texto, [self.fonte_grade], [b.__dict__ for b in blocos])

    def consultar_docente(self, docente: str) -> RespostaConsulta:
        blocos = sorted((b for b in self.blocos if b.docente == docente), key=lambda b: (b.dia, b.inicio or ""))
        disciplinas = sorted({f"{b.disciplina} ({b.turma})" for b in blocos})
        linhas = [f"- {NOMES_DIAS[b.dia]}, {b.inicio}–{b.fim}: {b.disciplina} [{b.turma}]" for b in blocos]
        texto = f"Aulas de {docente} na grade:\n" + "\n".join(linhas) + "\n" + self._aviso_grade()
        return RespostaConsulta(texto, [self.fonte_grade], [{"docente": docente, "disciplinas": disciplinas}])

    def consultar_turnos(self, pergunta: str = "") -> RespostaConsulta:
        cursos = self.horarios.get("turnos_cursos", [])
        # Curso citado que não existe na base (ex.: "curso de Medicina") -> não inventar
        citados = re.findall(
            r"\b(?:curso de )?(?:bacharelado em|tecnico em|licenciatura em|curso de|engenharia) ([a-z]+)",
            normalizar(pergunta),
        )
        nomes = " ".join(normalizar(c["curso"]) for c in cursos)
        ausentes = [c for c in citados if c not in nomes and c not in ("bacharelado", "tecnico", "licenciatura")]
        if ausentes:
            texto = (
                f"Não encontrei o curso \"{ausentes[0]}\" na base oficial do Campus Imperatriz. "
                "Cursos na base: " + "; ".join(c["curso"] for c in cursos) + "."
            )
            return RespostaConsulta(texto, _sem_repetir([_fonte(c, "horarios") for c in cursos]))
        texto = "Turno de funcionamento dos cursos:\n" + "\n".join(
            f"- {c['curso']}: {c['turno']}" for c in cursos
        )
        return RespostaConsulta(texto, _sem_repetir([_fonte(c, "horarios") for c in cursos]), cursos)

    def consultar_agora_ou_proxima(
        self, agora: datetime, so_proxima: bool, pergunta: str = ""
    ) -> RespostaConsulta:
        """Aula em andamento e/ou próxima aula. Precisa saber a turma do aluno."""
        turma, numero = self.turma_citada(pergunta)
        if turma is None:
            if numero is not None:
                return self._resposta_sem_grade(numero, None)
            pedido = f"De qual turma você é? Turmas com grade: {', '.join(self.turmas)}."
            return RespostaConsulta(pedido, [self.fonte_grade], pedido_esclarecimento=pedido)

        hora = agora.strftime("%H:%M")
        if not so_proxima and self.eh_dia_letivo(agora.date())[0]:
            for b in self.blocos_do_dia(agora.weekday(), turma=turma):
                if b.inicio and b.inicio <= hora < b.fim:
                    texto = f"Agora ({hora}) a turma {turma} está em {b.disciplina}, até {b.fim} ({b.docente})."
                    return RespostaConsulta(texto + "\n" + self._aviso_grade(), [self.fonte_grade], [b.__dict__], turma)

        for avanco in range(15):
            dia = agora.date() + timedelta(days=avanco)
            if not self.eh_dia_letivo(dia)[0]:
                continue
            for b in self.blocos_do_dia(dia.weekday(), turma=turma):
                if avanco == 0 and (b.inicio is None or b.inicio <= hora):
                    continue
                prefixo = "" if so_proxima else f"Agora ({hora}) a turma {turma} não está em aula. "
                texto = (
                    f"{prefixo}Próxima aula da turma {turma}: {b.disciplina}, "
                    f"{descrever_data(dia, agora.date())}, às {b.inicio} ({b.docente})."
                )
                return RespostaConsulta(texto + "\n" + self._aviso_grade(), [self.fonte_grade], [b.__dict__], turma)

        return RespostaConsulta(
            f"Não encontrei aulas da turma {turma} nos próximos 14 dias "
            "(fim das aulas, férias ou feriados no caminho).",
            [self.fonte_grade],
            turma=turma,
        )

    # ------------------------------------------------------------------
    # Contatos
    # ------------------------------------------------------------------
    def _setores(self) -> list[dict]:
        """Contatos + horários de funcionamento (ex.: Biblioteca), num só lugar."""
        setores = [dict(c) for c in self.contatos.get("contatos", [])]
        for f in self.horarios.get("funcionamento_setores", []):
            existente = next((s for s in setores if normalizar(f["setor"]) in normalizar(s["setor"])), None)
            if existente:
                existente["horario_funcionamento"] = f["horario"]
            else:
                setores.append({"setor": f["setor"], "horario_funcionamento": f["horario"], "fonte": f.get("fonte")})
        return setores

    def buscar_setores(self, pergunta: str) -> list[dict]:
        """Setores citados na pergunta, do mais parecido para o menos parecido."""
        texto = normalizar(pergunta)
        sinonimos = {
            "coordenador": "coordenacao", "coordenadora": "coordenacao", "coordenadores": "coordenacao",
            "coordenacoes": "coordenacao", "registro": "registro", "secretaria": "secretaria",
            "cc": "computacao", "computacao": "computacao",
        }
        palavras = {sinonimos.get(p, p) for p in _palavras(texto)}
        pontuados = []
        for setor in self._setores():
            nome = _palavras(setor["setor"])
            pontos = sum(1 for p in palavras if _combina(p, nome))
            if pontos:
                pontuados.append((pontos, setor))
        if not pontuados:
            return []
        melhor = max(p for p, _ in pontuados)
        return [s for p, s in pontuados if p == melhor]

    @staticmethod
    def _descrever_setor(setor: dict) -> list[str]:
        linhas = [f"{setor['setor']}:"]
        campos = (("email", "E-mail"), ("telefone", "Telefone"), ("site", "Site"),
                  ("endereco", "Endereço"), ("horario_funcionamento", "Funcionamento"))
        encontrou = False
        for chave, rotulo in campos:
            if setor.get(chave):
                linhas.append(f"- {rotulo}: {setor[chave]}")
                encontrou = encontrou or chave in ("email", "telefone", "horario_funcionamento")
        if not encontrou:
            linhas.append("- Contato não encontrado nos documentos oficiais da base.")
        return linhas

    def consultar_contato(self, pergunta: str) -> RespostaConsulta:
        setores = self.buscar_setores(pergunta)
        docente = self.docente_citado(pergunta)
        gabinete = next((s for s in self._setores() if "gabinete" in normalizar(s["setor"])), None)

        if not setores and docente:
            disciplinas = sorted({b.disciplina for b in self.blocos if b.docente == docente})
            texto = (
                f"{docente} aparece na grade como docente de: {', '.join(disciplinas)}. "
                "Porém, a base oficial não tem contatos individuais de professores."
            )
            return RespostaConsulta(texto, [self.fonte_grade], [{"docente": docente}])

        if not setores:
            texto = "Não encontrei esse contato na base oficial."
            if contem_termo(normalizar(pergunta), "professor") or contem_termo(normalizar(pergunta), "professora"):
                texto = "A base oficial não tem contatos individuais de professores."
            disponiveis = "; ".join(s["setor"] for s in self._setores())
            texto += f"\nSetores disponíveis na base: {disponiveis}."
            # Só pede esclarecimento se a pessoa não disse de quem é ("desse professor")
            vago = any(contem_termo(normalizar(pergunta), t) for t in ("desse", "dessa", "deste", "desta"))
            pedido = "De qual setor ou professor você quer o contato?" if vago else None
            return RespostaConsulta(texto, [], pedido_esclarecimento=pedido)

        linhas = []
        for setor in setores:
            linhas.extend(self._descrever_setor(setor))
        sem_contato = [s for s in setores if not (s.get("email") or s.get("telefone") or s.get("horario_funcionamento"))]
        if sem_contato and gabinete and gabinete not in setores:
            linhas.append(
                f"Sugestão: o Gabinete do campus atende pelo telefone {gabinete.get('telefone')} "
                f"e e-mail {gabinete.get('email')}."
            )
        fontes = [_fonte(s, "contatos") for s in setores if s.get("fonte")]
        return RespostaConsulta("\n".join(linhas), _sem_repetir(fontes), setores)
