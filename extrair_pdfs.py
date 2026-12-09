import json
import re
import unicodedata
from pathlib import Path
import pymupdf as fitz


BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "data" / "raw"
OUTPUT_FILE = BASE_DIR / "data" / "processed" / "documentos_paginas.json"


def gerar_doc_id(caminho_pdf: Path) -> str:
    """Gera um identificador ASCII estável a partir do nome do arquivo PDF."""
    normalizado = unicodedata.normalize("NFKD", caminho_pdf.stem)
    sem_acentos = "".join(c for c in normalizado if not unicodedata.combining(c))
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", sem_acentos.lower()).strip("-")
    return slug


def extrair_texto_pdf(caminho_pdf: Path) -> list[dict[str, object]]:
    """Extrai o texto de todas as páginas de um PDF usando PyMuPDF, começando na página 1."""
    paginas_extraidas: list[dict[str, object]] = []
    doc_id = gerar_doc_id(caminho_pdf)

    with fitz.open(caminho_pdf) as doc:
        total_paginas = len(doc)
        for numero_pagina, pagina in enumerate(doc, start=1):
            texto = pagina.get_text("text").strip()
            paginas_extraidas.append(
                {
                    "doc_id": doc_id,
                    "arquivo": caminho_pdf.name,
                    "pagina": numero_pagina,
                    "total_paginas": total_paginas,
                    "texto": texto,
                }
            )

    return paginas_extraidas


def extrair_todos_pdfs(diretorio_raw: Path, arquivo_saida: Path) -> list[dict[str, object]]:
    """Lê todos os PDFs de `diretorio_raw` e salva as páginas extraídas em JSON."""
    if not diretorio_raw.exists():
        raise FileNotFoundError(f"Diretório de entrada não encontrado: {diretorio_raw}")

    arquivos_pdf = sorted(diretorio_raw.glob("*.pdf"))
    if not arquivos_pdf:
        raise FileNotFoundError(f"Nenhum arquivo PDF encontrado em: {diretorio_raw}")

    todas_paginas: list[dict[str, object]] = []
    for caminho_pdf in arquivos_pdf:
        paginas = extrair_texto_pdf(caminho_pdf)
        todas_paginas.extend(paginas)
        print(f"[OK] {caminho_pdf.name}: {len(paginas)} página(s)")

    arquivo_saida.parent.mkdir(parents=True, exist_ok=True)
    with arquivo_saida.open("w", encoding="utf-8") as f:
        json.dump(todas_paginas, f, ensure_ascii=False, indent=2)

    print(
        f"\nConcluído: {len(arquivos_pdf)} PDF(s), "
        f"{len(todas_paginas)} página(s) salva(s) em {arquivo_saida}"
    )
    return todas_paginas


def main() -> None:
    """Ponto de entrada do script de extração de PDFs."""
    extrair_todos_pdfs(RAW_DIR, OUTPUT_FILE)


if __name__ == "__main__":
    main()
