"""Testes unitários do motor de recuperação TF-IDF + Similaridade de Cosseno."""

import unittest
from pathlib import Path

from contracts import ChunkDocumental
from retrieval import IndiceTFIDF, recuperar_chunks, tokenizar

CHUNKS_REAIS = Path(__file__).resolve().parents[2] / "data" / "processed" / "chunks.json"


class TestIndiceTFIDF(unittest.TestCase):
    def setUp(self) -> None:
        self.chunks = [
            ChunkDocumental(
                id="c1",
                documento="PPC_CC.pdf",
                pagina=12,
                categoria="curriculo",
                texto="A disciplina Inteligencia Artificial tem como pre-requisito Estrutura de Dados.",
            ),
            ChunkDocumental(
                id="c2",
                documento="PPC_CC.pdf",
                pagina=45,
                categoria="regulamento",
                texto="O estagio supervisionado obrigatorio exige carga horaria minima de 160 horas.",
            ),
            ChunkDocumental(
                id="c3",
                documento="Calendario_2026.pdf",
                pagina=3,
                categoria="calendario",
                texto="Inicio do semestre letivo 2026.1 e acolhimento dos veteranos.",
            ),
        ]

    def test_recupera_chunk_mais_relevante_no_topo(self) -> None:
        resultados = recuperar_chunks("qual o pre-requisito de inteligencia artificial?", self.chunks, top_k=2)
        self.assertGreaterEqual(len(resultados), 1)
        self.assertEqual(resultados[0].chunk.id, "c1")
        self.assertGreater(resultados[0].score, 0.2)

    def test_filtro_por_categoria(self) -> None:
        resultados = recuperar_chunks("semestre 2026", self.chunks, categoria="calendario")
        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0].chunk.id, "c3")

    def test_consulta_sem_correspondencia_retorna_vazio(self) -> None:
        resultados = recuperar_chunks("receita de bolo de cenoura", self.chunks)
        self.assertEqual(resultados, [])

    def test_normalizacao_plurais_e_romanos(self) -> None:
        tokens_singular = tokenizar("perfil civil calculo I IFMA Campus Imperatriz", incluir_bigramas=False)
        tokens_plural = tokenizar("perfis civis calculo I", incluir_bigramas=False)
        self.assertEqual(tokens_singular, ["perfil", "civil", "calcul", "i"])
        self.assertEqual(tokens_singular, tokens_plural)

    def test_expansao_siglas_documento_e_desempate_por_curso(self) -> None:
        chunks_cursos = [
            ChunkDocumental(
                id="ee_1",
                documento="PPC-Engenharia-Eletrica-2023-reformulado.pdf",
                pagina=30,
                categoria="curriculo",
                texto="Carga horaria total de atividades complementares e estagio curricular.",
            ),
            ChunkDocumental(
                id="cc_1",
                documento="CC-2023-1-MATRIZ.pdf",
                pagina=2,
                categoria="curriculo",
                texto="Carga horaria total de atividades complementares e estagio supervisionado.",
            ),
        ]
        resultados = recuperar_chunks(
            "carga horaria de estagio em Ciencia da Computacao",
            chunks_cursos,
            top_k=2,
        )
        self.assertEqual(len(resultados), 2)
        self.assertEqual(resultados[0].chunk.id, "cc_1")

    def test_piso_norma_evita_vies_de_chunk_muito_curto(self) -> None:
        chunks_tamanhos = [
            ChunkDocumental(
                id="capa",
                documento="Calendario-2026.pdf",
                pagina=1,
                categoria="calendario",
                texto="Trancamento",
            ),
            ChunkDocumental(
                id="conteudo",
                documento="Calendario-2026.pdf",
                pagina=6,
                categoria="calendario",
                texto=(
                    "Prazo final para solicitacao de trancamento de matricula no semestre "
                    "letivo 2026.1 junto ao Registro Academico do curso."
                ),
            ),
        ]
        resultados = recuperar_chunks(
            "qual o prazo final para trancamento de matricula?",
            chunks_tamanhos,
            top_k=2,
        )
        self.assertEqual(resultados[0].chunk.id, "conteudo")

    def test_cache_recuperar_chunks_reutiliza_indice(self) -> None:
        r1 = recuperar_chunks("estagio supervisionado", self.chunks)
        r2 = recuperar_chunks("estagio supervisionado", self.chunks)
        self.assertEqual(r1, r2)

    @unittest.skipUnless(CHUNKS_REAIS.is_file(), "chunks.json ainda não gerado")
    def test_indice_sobre_base_real_do_projeto(self) -> None:
        indice = IndiceTFIDF.de_arquivo_json(CHUNKS_REAIS)
        resultados = indice.buscar("carga horaria estagio supervisionado", top_k=3)
        self.assertEqual(len(resultados), 3)
        self.assertGreaterEqual(resultados[0].score, resultados[1].score)


if __name__ == "__main__":
    unittest.main()