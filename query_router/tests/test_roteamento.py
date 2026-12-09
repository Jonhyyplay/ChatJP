"""Testes do roteamento. Rodar com:  python -m unittest discover -s query_router/tests -t .

Usam uma cópia dos dados reais do Integrante 01 (pasta tests/dados), para que
os testes funcionem mesmo antes da branch feature/document-loader ser juntada.
Todos fingem que "agora" é quarta-feira, 09/12/2026, 19h30 (data do benchmark).
"""

import unittest
from datetime import date, datetime
from pathlib import Path

from query_router import (
    RoteadorConsultas,
    classificar_intencao,
    interpretar_data,
    interpretar_semana,
    interpretar_turno,
)

DADOS = Path(__file__).resolve().parent / "dados"
AGORA = datetime(2026, 12, 9, 19, 30)  # quarta-feira
HOJE = AGORA.date()


class TestDatas(unittest.TestCase):
    def data(self, pergunta, hoje=HOJE):
        resultado = interpretar_data(pergunta, hoje)
        return resultado.data if resultado else None

    def test_palavras_relativas(self):
        self.assertEqual(self.data("vai ter aula hoje?"), date(2026, 12, 9))
        self.assertEqual(self.data("Vai ter aula amanhã?"), date(2026, 12, 10))
        self.assertEqual(self.data("e depois de amanhã?"), date(2026, 12, 11))
        self.assertEqual(self.data("teve aula ontem?"), date(2026, 12, 8))

    def test_dias_da_semana(self):
        self.assertEqual(self.data("aulas de sexta"), date(2026, 12, 11))
        self.assertEqual(self.data("aulas na segunda-feira"), date(2026, 12, 14))
        self.assertEqual(self.data("aula de quarta"), HOJE)  # hoje já é quarta

    def test_proxima_no_mesmo_dia_pula_uma_semana(self):
        self.assertEqual(self.data("aula na próxima quarta?"), date(2026, 12, 16))
        self.assertEqual(self.data("aula quarta que vem?"), date(2026, 12, 16))

    def test_datas_numericas_e_por_extenso(self):
        self.assertEqual(self.data("tem aula 15/12?"), date(2026, 12, 15))
        self.assertEqual(self.data("tem aula 20/11/2026?"), date(2026, 11, 20))
        self.assertEqual(self.data("tem aula 20 de novembro?"), date(2026, 11, 20))
        self.assertIsNone(self.data("tem aula 31/02?"))

    def test_dia_do_mes_que_ja_passou_vai_para_o_proximo_mes(self):
        self.assertEqual(self.data("tem aula dia 20?"), date(2026, 12, 20))
        self.assertEqual(self.data("tem aula dia 5?"), date(2027, 1, 5))

    def test_semanas(self):
        self.assertEqual(interpretar_semana("essa semana", HOJE)[:2], (HOJE, date(2026, 12, 13)))
        self.assertEqual(
            interpretar_semana("semana que vem", HOJE)[:2], (date(2026, 12, 14), date(2026, 12, 20))
        )
        self.assertEqual(
            interpretar_semana("fim de semana", HOJE)[:2], (date(2026, 12, 12), date(2026, 12, 13))
        )

    def test_turno_nao_confunde_amanha_com_manha(self):
        self.assertIsNone(interpretar_turno("vai ter aula amanhã?"))
        self.assertEqual(interpretar_turno("aulas amanhã de manhã"), "manha")
        self.assertEqual(interpretar_turno("sexta à noite"), "noite")


class TestIntencoes(unittest.TestCase):
    CASOS = {
        "Vai ter aula amanhã?": "calendario",
        "Quais os feriados de 2026?": "calendario",
        "Quando é o SEMIC?": "calendario",
        "Quais aulas tenho sexta à noite?": "horario",
        "Quem dá aula de Algoritmos?": "horario",
        "Qual o e-mail da coordenação?": "contato",
        "Qual o endereço da reitoria?": "contato",
        "Quais são os pré-requisitos de Compiladores?": "rag",
        "Qual a carga horária do estágio?": "rag",
        "Quais matérias têm pré-requisito?": "rag",  # empate -> RAG (caminho seguro)
    }

    def test_casos(self):
        for pergunta, esperado in self.CASOS.items():
            with self.subTest(pergunta=pergunta):
                self.assertEqual(classificar_intencao(pergunta).intencao, esperado)

    def test_pergunta_sem_termos_tem_confianca_zero(self):
        resultado = classificar_intencao("me conte uma curiosidade")
        self.assertEqual((resultado.intencao, resultado.confianca), ("rag", 0.0))


class BaseTeste(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roteador = RoteadorConsultas(pasta_dados=DADOS)

    def responder(self, pergunta, agora=AGORA):
        return self.roteador.responder(pergunta, agora=agora)


class TestCalendarioReal(BaseTeste):
    def test_dia_letivo(self):
        r = self.responder("Vai ter aula amanhã?")
        self.assertIn("Sim", r.resposta)
        self.assertEqual(r.fontes[0]["pagina"], 14)

    def test_feriado(self):
        r = self.responder("Tem aula no dia 20 de novembro?")
        self.assertIn("Não", r.resposta)
        self.assertIn("Consciência Negra", r.resposta)

    def test_ponto_facultativo(self):
        self.assertIn("ponto facultativo", self.responder("Tem aula 28/10?").resposta)

    def test_depois_do_fim_das_aulas_e_reposicao(self):
        r = self.responder("Vai ter aula dia 21/12?")
        self.assertIn("terminaram em 18/12/2026", r.resposta)
        self.assertIn("Reposição", r.resposta)

    def test_ano_fora_da_base_nao_inventa(self):
        r = self.responder("Em que data começam as aulas do semestre 2027.1?")
        self.assertIn("Não encontrei informações de 2027", r.resposta)

    def test_busca_de_eventos(self):
        self.assertIn("22/10/2026 a 23/10/2026", self.responder("Quando é o SEMIC?").resposta)
        feriados = self.responder("Quais os feriados de 2026?").resposta
        self.assertIn("Aniversário de Imperatriz", feriados)
        self.assertIn("Natal", feriados)

    def test_proximo_feriado_mostra_so_os_futuros(self):
        r = self.responder("Qual o próximo feriado?")
        self.assertIn("Natal", r.resposta)
        self.assertNotIn("Carnaval", r.resposta)

    def test_calendario_tecnico(self):
        r = self.responder("Quando é a formatura dos cursos técnicos?")
        self.assertIn("ensino técnico", r.resposta)
        self.assertIn("22/12/2026", r.resposta)

    def test_data_provavel_e_sinalizada(self):
        r = self.responder("Quando é a colação de grau?")
        self.assertIn("data provável", r.resposta)

    def test_dias_com_aula_na_semana(self):
        r = self.responder("Quais dias tem aula essa semana?")
        self.assertIn("quinta-feira (10/12): tem aula", r.resposta)
        self.assertIn("sábado (12/12): sem aula", r.resposta)


class TestHorariosReal(BaseTeste):
    def test_aulas_seguidas_viram_um_bloco(self):
        r = self.responder("Quais aulas o 1º período tem na segunda-feira?")
        self.assertIn("18:10–20:40: Algoritmos e Tec. Program (EMMANUEL)", r.resposta)
        self.assertEqual(r.turma, "C.C I")

    def test_formas_de_citar_a_turma(self):
        for pergunta in ("aulas do C.C VII na segunda", "aulas do 7º período na segunda",
                         "aulas do sétimo período na segunda", "aulas da CC VII na segunda"):
            with self.subTest(pergunta=pergunta):
                self.assertEqual(self.responder(pergunta).turma, "C.C VII")

    def test_sempre_avisa_que_a_grade_e_de_2024(self):
        self.assertIn("2024.1", self.responder("Quais aulas tenho segunda?").resposta)

    def test_sem_turma_mostra_todas_e_sugere_filtrar(self):
        r = self.responder("Quais aulas tenho segunda?")
        self.assertIn("[C.C III]", r.resposta)
        self.assertIn("informe seu período", r.resposta)

    def test_grade_incompleta_e_avisada(self):
        r = self.responder("Quais aulas o 5º período tem na sexta-feira à noite?")
        self.assertIn("grade incompleta", r.resposta)

    def test_periodo_sem_grade_nao_inventa(self):
        self.assertIn("Não encontrei a grade do 2º período", self.responder("aulas do 2º período na terça").resposta)

    def test_outro_curso_sem_grade(self):
        r = self.responder("Quais aulas o Técnico em Informática (Integrado) tem na quarta de manhã?")
        self.assertIn("não tem a grade semanal", r.resposta)

    def test_curso_inexistente(self):
        r = self.responder("Qual o turno do curso de Bacharelado em Medicina?")
        self.assertIn('Não encontrei o curso "medicina"', r.resposta)

    def test_turma_e_dia_sem_palavra_chave_vao_para_horario(self):
        r = self.responder("Quais disciplinas e professores constam na segunda-feira para o 7º período?")
        self.assertEqual(r.intencao, "horario")
        self.assertIn("Padrões de Projeto", r.resposta)

    def test_disciplina_e_docente(self):
        self.assertIn("EMMANUEL", self.responder("Quem dá aula de Algoritmos?").resposta)
        self.assertIn("ADRIANO SANTOS", self.responder("A aula de IA é que dia?").resposta)

    def test_proxima_aula_pede_a_turma(self):
        r = self.responder("Qual minha próxima aula?")
        self.assertIsNotNone(r.pedido_esclarecimento)
        self.assertIn("C.C I", r.resposta)

    def test_aula_agora_e_proxima(self):
        r = self.responder("Que aula o 1º período tem agora?")  # quarta 19h30
        self.assertIn("Metodologia Científica", r.resposta)
        r = self.responder("Qual a próxima aula do 1º período?")
        self.assertIn("Intro.Ciencia Computação", r.resposta)

    def test_proxima_aula_pula_feriado(self):
        # Quinta 19/11, 23h: sexta 20/11 é feriado e a grade do C.C I não tem sexta -> segunda 23/11
        r = self.responder("Qual a próxima aula do 1º período?", agora=datetime(2026, 11, 19, 23, 0))
        self.assertIn("23/11/2026", r.resposta)


class TestContatosReal(BaseTeste):
    def test_contato_completo(self):
        r = self.responder("Qual o telefone e e-mail do gabinete?")
        self.assertIn("gabinete.itz@ifma.edu.br", r.resposta)
        self.assertIn("(99) 3525-4745", r.resposta)

    def test_varios_setores_nao_fica_preso_no_primeiro(self):
        r = self.responder("Qual o e-mail do Gabinete e da Comunicação?")
        self.assertIn("gabinete.itz@", r.resposta)
        self.assertIn("comunicacao.imperatriz@", r.resposta)

    def test_contato_vazio_nao_e_inventado(self):
        r = self.responder("Qual o e-mail da coordenação de Ciência da Computação?")
        self.assertIn("não encontrado nos documentos oficiais", r.resposta)
        self.assertIn("Gabinete", r.resposta)  # sugere um contato que existe

    def test_setor_fora_da_base(self):
        r = self.responder("Qual o telefone do restaurante universitário?")
        self.assertIn("Não encontrei esse contato na base oficial", r.resposta)
        self.assertIsNone(r.pedido_esclarecimento)

    def test_professor_sem_contato_na_base(self):
        r = self.responder("Contato do professor Emmanuel")
        self.assertIn("não tem contatos individuais de professores", r.resposta)

    def test_horario_da_biblioteca(self):
        self.assertIn("08h às 21h", self.responder("Qual o horário da biblioteca?").resposta)


class TestRotaRagEContrato(BaseTeste):
    def test_sem_funcao_rag_devolve_resposta_vazia(self):
        r = self.responder("Quais os pré-requisitos de IA?")
        self.assertEqual((r.rota, r.resposta), ("rag", None))

    def test_chama_a_funcao_rag_do_integrante_04(self):
        roteador = RoteadorConsultas(pasta_dados=DADOS, funcao_rag=lambda p: "resposta do RAG")
        self.assertEqual(roteador.responder("Qual a ementa de IA?", agora=AGORA).resposta, "resposta do RAG")

    def test_converte_para_o_contrato_do_grupo(self):
        try:
            import contracts  # noqa: F401  (existe na raiz do repositório ChatJP)
        except ImportError:
            self.skipTest("contracts.py não está disponível fora do repositório")
        resultado = self.roteador.consultar("Vai ter aula amanhã?", agora=AGORA)
        self.assertEqual(resultado.rota, "calendario")
        self.assertEqual(self.roteador.consultar("Qual minha próxima aula?", AGORA).rota, "esclarecimento")
        self.assertEqual(self.roteador.consultar("Qual o e-mail do gabinete?", AGORA).rota, "contatos")
        self.assertEqual(resultado.data_resolvida, date(2026, 12, 10))
        self.assertTrue(resultado.fontes[0].documento.startswith("Calendario-Academico"))


class TestAvaliacao(unittest.TestCase):
    """Protege contra mudanças que pioram o roteamento sem ninguém perceber."""

    def test_acuracia_minima(self):
        from query_router.avaliacao import PERGUNTAS_TESTE, avaliar

        self.assertGreaterEqual(avaliar(AGORA, pasta_dados=DADOS)["acuracia"], 0.9)
        self.assertGreaterEqual(avaliar(AGORA, PERGUNTAS_TESTE, DADOS)["acuracia"], 0.9)


if __name__ == "__main__":
    unittest.main()
