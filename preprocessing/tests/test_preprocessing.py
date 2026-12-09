"""Testes unitários e de integração para limpeza textual, metadados, chunking e overlap."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from contracts import ChunkDocumental
from preprocessing.chunking import dividir_em_chunks
from preprocessing.limpeza import detectar_linhas_repetidas, limpar_texto
from preprocessing.metadados import (
    construir_chunk_documental,
    gerar_chunk_id,
    inferir_categoria,
    inferir_curso,
)
from preprocessing.pipeline import (
    OUTPUT_CHUNKS_PADRAO,
    carregar_chunks,
    executar_pipeline,
    processar_paginas_para_chunks,
)


class TestLimpezaTextual(unittest.TestCase):
    def test_remove_hifenizacao_de_quebra_de_linha(self) -> None:
        bruto = "O desen-\nvolvimento de algorit-\nmos estruturados."
        self.assertEqual(limpar_texto(bruto), "O desenvolvimento de algoritmos estruturados.")

    def test_remove_caracteres_invisiveis_e_normaliza_espacos(self) -> None:
        bruto = "Texto\u200b   com\t\tespaços\x00  extras\n\n\n\nParágrafo 2"
        self.assertEqual(limpar_texto(bruto), "Texto com espaços extras\n\nParágrafo 2")

    def test_detecta_e_remove_cabecalho_repetido_e_paginacao(self) -> None:
        paginas = [
            f"PPC Curso X ❚Campus Imperatriz\nConteúdo relevante da página {i}.\nPágina {i} de 5"
            for i in range(1, 6)
        ]
        ruido = detectar_linhas_repetidas(paginas)
        self.assertIn("PPC Curso X ❚Campus Imperatriz", ruido)

        limpa = limpar_texto(paginas[2], linhas_ruido=ruido)
        self.assertNotIn("PPC Curso X ❚Campus Imperatriz", limpa)
        self.assertNotIn("Página 3 de 5", limpa)
        self.assertEqual(limpa, "Conteúdo relevante da página 3.")

    def test_compacta_pontilhado_de_sumario(self) -> None:
        bruto = "1. Introdução .................... 12"
        self.assertEqual(limpar_texto(bruto), "1. Introdução ... 12")


class TestMetadados(unittest.TestCase):
    def test_inferencia_de_categorias(self) -> None:
        self.assertEqual(inferir_categoria("Calendario-Academico-SUPERIOR-2026.pdf"), "calendario")
        self.assertEqual(inferir_categoria("CIENCIA-DA-COMPUTACAO-TARDE-E-NOITE.pdf"), "horarios")
        self.assertEqual(inferir_categoria("CC-2023-1-MATRIZ.pdf"), "curriculo")
        self.assertEqual(
            inferir_categoria("PPC-Informatica-Int.pdf", "Ementa: Programação estruturada e algoritmos."),
            "ementa",
        )
        self.assertEqual(
            inferir_categoria("PPC-Edificacoes-Sub.pdf", "O estágio curricular supervisionado é obrigatório."),
            "regulamento",
        )

    def test_inferencia_de_cursos(self) -> None:
        self.assertEqual(inferir_curso("Projeto-C-Computacao-Versão-Final-IF-ITZ.pdf"), "Ciência da Computação")
        self.assertEqual(inferir_curso("PPC-Engenharia-Eletrica-2023-reformulado.pdf"), "Engenharia Elétrica")
        self.assertEqual(inferir_curso("PPC-Informatica-Int.pdf"), "Técnico em Informática (Integrado)")
        self.assertEqual(inferir_curso("PPC-Edificacoes-Sub.pdf"), "Técnico em Edificações (Subsequente)")

    def test_geracao_id_deterministico_e_contrato(self) -> None:
        self.assertEqual(gerar_chunk_id("ppc-computacao", 12, 3), "ppc-computacao_p012_c003")
        chunk = construir_chunk_documental(
            doc_id="ppc-computacao",
            arquivo="Projeto-C-Computacao-Versão-Final-IF-ITZ.pdf",
            pagina=12,
            indice_chunk=1,
            texto="Ementa: Estruturas de Dados lineares e árvores.",
        )
        self.assertIsInstance(chunk, ChunkDocumental)
        reconstruido = ChunkDocumental.from_dict(chunk.to_dict())
        self.assertEqual(reconstruido, chunk)


class TestChunkingComOverlap(unittest.TestCase):
    def test_valida_parametros_invalidos(self) -> None:
        with self.assertRaises(ValueError):
            dividir_em_chunks("texto", tamanho_chunk=0)
        with self.assertRaises(ValueError):
            dividir_em_chunks("texto", tamanho_chunk=100, overlap=100)
        with self.assertRaises(ValueError):
            dividir_em_chunks("texto", tamanho_chunk=100, overlap=-5)

    def test_texto_vazio_retorna_lista_vazia(self) -> None:
        self.assertEqual(dividir_em_chunks("   \n\t  "), [])

    def test_texto_curto_retorna_unico_chunk(self) -> None:
        texto = "Disciplina de Banco de Dados I com carga horária de 60 horas."
        self.assertEqual(dividir_em_chunks(texto, tamanho_chunk=200, overlap=40), [texto])

    def test_overlap_preserva_contexto_entre_chunks_adjacentes(self) -> None:
        frases = [
            f"A disciplina COMP{i:03d} aborda fundamentos essenciais de computação e prática em laboratório."
            for i in range(1, 15)
        ]
        texto = " ".join(frases)
        chunks = dividir_em_chunks(texto, tamanho_chunk=300, overlap=80, tamanho_minimo=40)

        self.assertGreater(len(chunks), 2)
        for c in chunks[:-1]:
            self.assertLessEqual(len(c), 300)

        # Verifica continuidade (palavras do fim de um chunk aparecem no início do próximo)
        for anterior, proximo in zip(chunks, chunks[1:]):
            palavras_fim = anterior.split()[-4:]
            self.assertTrue(
                any(palavra in proximo[:120] for palavra in palavras_fim),
                f"Overlap não preservado entre:\n{anterior[-80:]!r}\ne\n{proximo[:80]!r}",
            )

    def test_nao_gera_loop_infinito_em_token_gigante(self) -> None:
        texto = "".join(chr(65 + (i % 26)) for i in range(1000))
        chunks = dividir_em_chunks(texto, tamanho_chunk=250, overlap=50)
        self.assertGreaterEqual(len(chunks), 4)


class TestPipelineIntegracao(unittest.TestCase):
    def test_pipeline_em_memoria_ignora_pagina_vazia(self) -> None:
        paginas = [
            {"doc_id": "doc-teste", "arquivo": "PPC-Teste.pdf", "pagina": 1, "texto": "   "},
            {
                "doc_id": "doc-teste",
                "arquivo": "PPC-Teste.pdf",
                "pagina": 2,
                "texto": "Ementa: Fundamentos de Inteligência Artificial e aprendizado de máquina.",
            },
        ]
        chunks, stats = processar_paginas_para_chunks(paginas, tamanho_chunk=500, overlap=100)
        self.assertEqual(stats["paginas_vazias_ignoradas"], 1)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].pagina, 2)
        self.assertEqual(chunks[0].categoria, "ementa")

    def test_executar_pipeline_em_diretorio_temporario(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "paginas.json"
            saida = Path(tmp) / "chunks.json"
            stats_path = Path(tmp) / "stats.json"
            entrada.write_text(
                json.dumps(
                    [
                        {
                            "doc_id": "cal-2026",
                            "arquivo": "Calendario-Academico-SUPERIOR-2026.pdf",
                            "pagina": 1,
                            "texto": "Início das aulas em fevereiro de 2026 no Campus Imperatriz.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            chunks, stats = executar_pipeline(entrada, saida, stats_path)
            self.assertEqual(len(chunks), 1)
            self.assertEqual(stats["total_chunks_gerados"], 1)
            recarregados = carregar_chunks(saida)
            self.assertEqual(recarregados, chunks)

    def test_base_processada_real_obedece_contrato(self) -> None:
        self.assertTrue(OUTPUT_CHUNKS_PADRAO.is_file(), "data/processed/chunks.json deve existir")
        chunks = carregar_chunks(OUTPUT_CHUNKS_PADRAO)
        self.assertGreater(len(chunks), 500)
        ids = {c.id for c in chunks}
        self.assertEqual(len(ids), len(chunks), "Todos os chunk IDs devem ser únicos")
        for c in chunks:
            self.assertTrue(c.texto.strip())
            self.assertTrue(c.documento)
            self.assertIsNotNone(c.pagina)


if __name__ == "__main__":
    unittest.main()
