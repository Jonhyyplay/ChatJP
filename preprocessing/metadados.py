"""Classificação de categorias documentais e preservação de metadados dos chunks."""

from __future__ import annotations

import re
import unicodedata

from contracts import ChunkDocumental


def _normalizar_ascii(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    sem_acentos = "".join(c for c in nfkd if not unicodedata.combining(c))
    return sem_acentos.lower()


def inferir_curso(nome_arquivo: str) -> str:
    """Identifica o curso ou escopo institucional a partir do nome do documento."""
    norm = _normalizar_ascii(nome_arquivo)
    if "computacao" in norm or norm.startswith("cc-"):
        return "Ciência da Computação"
    if "eletrica" in norm or "-ee" in norm or "matriz-curricular-ee" in norm:
        return "Engenharia Elétrica"
    if "informatica" in norm:
        return "Técnico em Informática (Integrado)"
    if "edificacoes" in norm:
        return "Técnico em Edificações (Subsequente)"
    if "calendario" in norm and "superior" in norm:
        return "Ensino Superior (Institucional)"
    if "calendario" in norm and "tecnico" in norm:
        return "Ensino Técnico (Institucional)"
    return "Institucional"


def inferir_categoria(nome_arquivo: str, texto_trecho: str = "") -> str:
    """Classifica o trecho nas categorias previstas nos contratos do ChatJP."""
    arq = _normalizar_ascii(nome_arquivo)
    txt = _normalizar_ascii(texto_trecho)

    if "calendario" in arq:
        return "calendario"
    if "tarde-e-noite" in arq or "horario" in arq:
        return "horarios"
    if "matriz" in arq:
        return "curriculo"

    # Para PPCs, refina entre ementa, regulamento e currículo pelo conteúdo do trecho
    if any(
        termo in txt
        for termo in (
            "ementa:",
            "ementa\n",
            "bibliografia basica",
            "bibliografia complementar",
            "pre-requisito",
            "carga horaria:",
        )
    ):
        return "ementa"

    if any(
        termo in txt
        for termo in (
            "estagio curricular",
            "trabalho de conclusao",
            "atividades complementares",
            "avaliacao da aprendizagem",
            "criterios de aprovacao",
            "frequencia minima",
        )
    ):
        return "regulamento"

    return "curriculo"


def gerar_doc_slug(doc_id: str, nome_arquivo: str) -> str:
    """Garante um slug ASCII estável para compor o identificador do chunk."""
    base = doc_id.strip() if doc_id else nome_arquivo.rsplit(".", 1)[0]
    norm = _normalizar_ascii(base)
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return slug or "documento"


def gerar_chunk_id(doc_slug: str, pagina: int | None, indice_chunk: int) -> str:
    """Gera identificador determinístico no formato '<doc_slug>_p<NNN>_c<NNN>'."""
    pag = f"p{pagina:03d}" if pagina is not None else "p000"
    return f"{doc_slug}_{pag}_c{indice_chunk:03d}"


def construir_chunk_documental(
    *,
    doc_id: str,
    arquivo: str,
    pagina: int | None,
    indice_chunk: int,
    texto: str,
    categoria: str | None = None,
) -> ChunkDocumental:
    """Instancia `ChunkDocumental` preservando documento, página e categoria."""
    slug = gerar_doc_slug(doc_id, arquivo)
    cat = categoria or inferir_categoria(arquivo, texto)
    return ChunkDocumental(
        id=gerar_chunk_id(slug, pagina, indice_chunk),
        documento=arquivo,
        pagina=pagina,
        categoria=cat,
        texto=texto,
    )
