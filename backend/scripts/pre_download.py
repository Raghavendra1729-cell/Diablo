import sys

from fastembed import SparseTextEmbedding, TextEmbedding

DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"


def main() -> int:
    for name, load in ((DENSE_MODEL, TextEmbedding), (SPARSE_MODEL, SparseTextEmbedding)):
        try:
            load(model_name=name, threads=1)
        except Exception as error:
            print(f"could not download {name}: {error}", file=sys.stderr)
            return 1
        print(f"downloaded {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
