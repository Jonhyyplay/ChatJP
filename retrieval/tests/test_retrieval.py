"""Testes unitários do motor de recuperação TF-IDF + Similaridade de Cosseno."""

import unittest
from pathlib import Path

from contracts import ChunkDocumental
from retrieval import IndiceTFIDF, recuperar_chunks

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

    @unittest.skipUnless(CHUNKS_REAIS.is_file(), "chunks.json ainda não gerado")
    def test_indice_sobre_base_real_do_projeto(self) -> None:
        indice = IndiceTFIDF.de_arquivo_json(CHUNKS_REAIS)
        resultados = indice.buscar("carga horaria estagio supervisionado", top_k=3)
        self.assertEqual(len(resultados), 3)
        self.assertGreaterEqual(resultados[0].score, resultados[1].score)


if __name__ == "__main__":
    unittest.main()