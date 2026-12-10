"""Gera os dois gráficos da avaliação experimental usados no texto do TCC.

Lê os mesmos registros da página Experimento do site (``record.json`` de cada
tentativa, manifesto principal e ``precos.json``) por meio de
``contextlab.viewer.experiment.experiment_summary``. Assim, os números dos
gráficos coincidem com os das tabelas do TCC e do site.

Saídas (PDF vetorial, em tons de cinza, com a fonte do texto da tese):
  tokens-por-tentativa.pdf    tokens de entrada de cada tentativa, por estratégia
  esforco-por-funcao.pdf      esforço por suíte aprovada, por função (tokens e custo)

Uso, a partir da raiz do repositório (requer matplotlib e as fontes Latin Modern de uma
instalação TeX, localizadas por kpsewhich):
  python -m pip install matplotlib
  PYTHONPATH=src python experimento-tcc/figuras/graficos_tcc.py PASTA_DE_SAIDA
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

from contextlab.viewer.experiment import experiment_summary  # noqa: E402

PASTA = Path(__file__).resolve().parents[1]
ESTRATEGIAS = ("L", "R", "A")
NOMES = {"L": "L (local)", "R": "R (recuperado)", "A": "A (autônomo)"}
CINZAS = {"L": "0.15", "R": "0.55", "A": "0.82"}
LARGURA_TEXTO = 16 / 2.54  # largura do texto da tese, em polegadas



def registrar_fontes() -> None:
    """Usa a Latin Modern, a mesma fonte do texto da tese, a partir da instalação TeX."""
    for arquivo in ("lmroman10-regular.otf", "lmroman10-italic.otf", "lmmono10-regular.otf"):
        caminho = subprocess.run([shutil.which("kpsewhich") or "kpsewhich", arquivo],
                                 capture_output=True, text=True, check=True).stdout.strip()
        font_manager.fontManager.addfont(caminho)


registrar_fontes()
plt.rcParams.update({
    "font.family": "Latin Modern Roman",
    "mathtext.fontset": "custom",
    "mathtext.rm": "Latin Modern Roman",
    "mathtext.it": "Latin Modern Roman:italic",
    "font.size": 9,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "pdf.fonttype": 42,
})


def numero(valor: float, casas: int = 0) -> str:
    """Formata com vírgula decimal e ponto de milhar, como no texto da tese."""
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def rotulo_funcao(simbolo: str) -> str:
    """Nome curto da função, igual ao da Tabela de esforço (ex.: br.cpf.validate)."""
    partes = simbolo.split(".")
    if partes[0] == "stdnum":
        nome = ".".join(partes[1:])
    elif len(partes) >= 2 and partes[-2][:1].isupper():
        nome = ".".join(partes[-2:]) if partes[-2] == "VersionConfig" else partes[-1]
    else:
        nome = partes[-1]
    return nome


def grafico_tokens(resumo: dict, saida: Path) -> None:
    tentativas = resumo["attempts"]
    fig, ax = plt.subplots(figsize=(LARGURA_TEXTO, 2.6))
    for linha, c in enumerate(reversed(ESTRATEGIAS)):
        medidas = sorted((a for a in tentativas if a["condition"] == c and a["input_tokens"] is not None),
                         key=lambda a: a["order"])
        for k, a in enumerate(medidas):
            y = linha + ((k * 37) % 9 - 4) * 0.035  # deslocamento fixo para separar pontos próximos
            ax.scatter(a["input_tokens"] / 1000, y, s=16, linewidths=0.8, zorder=3,
                       facecolors="black" if a["approved"] else "white", edgecolors="black")
        media = sum(a["input_tokens"] for a in medidas) / len(medidas) / 1000
        ax.plot([media, media], [linha - 0.3, linha + 0.3], color="black", linewidth=1.6, zorder=4)
        ax.annotate("média " + numero(media, 1) + " mil", (media, linha + 0.3), xytext=(0, 2),
                    textcoords="offset points", ha="center", va="bottom", fontsize=8)
    ax.set_yticks(range(3), [NOMES[c] for c in reversed(ESTRATEGIAS)])
    ax.set_ylim(-0.6, 2.75)
    ax.set_xlim(left=0)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: numero(v)))
    ax.set_xlabel(r"$\mathit{Tokens}$ de entrada por tentativa (mil)")
    ax.grid(axis="x", color="0.85", linewidth=0.5)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.scatter([], [], s=16, facecolors="black", edgecolors="black", label="suíte aprovada")
    ax.scatter([], [], s=16, facecolors="white", edgecolors="black", label="não aprovada")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, frameon=False, fontsize=8,
              handletextpad=0.2, columnspacing=1.5)
    fig.tight_layout()
    fig.savefig(saida)
    plt.close(fig)


def esforco(resumo: dict) -> list[tuple[str, dict]]:
    """Esforço por suíte aprovada: consumo de todas as tentativas ÷ suítes aprovadas.

    Indefinido (None) sem suíte aprovada ou com tentativa sem contagem de tokens,
    a mesma regra da Seção de QP3 e da página Experimento.
    """
    tentativas = resumo["attempts"]
    linhas = []
    for projeto in resumo["projects"]:
        for alvo in projeto["targets"]:
            valores = {}
            for c in ESTRATEGIAS:
                xs = [a for a in tentativas if a["target"] == alvo["id"] and a["condition"] == c]
                aprovadas = sum(a["approved"] for a in xs)
                completo = all(a["input_tokens"] is not None for a in xs)
                valores[c] = ({"tokens": sum(a["input_tokens"] for a in xs) / aprovadas / 1000,
                               "custo": sum(a["cost"] for a in xs) / aprovadas}
                              if aprovadas and completo else None)
            linhas.append((rotulo_funcao(alvo["symbol"]), valores))
    return linhas


def grafico_esforco(resumo: dict, saida: Path) -> None:
    linhas = esforco(resumo)
    fig, eixos = plt.subplots(1, 2, figsize=(LARGURA_TEXTO, 5.2), sharey=True)
    altura = 0.26
    for ax, medida, titulo, casas in ((eixos[0], "tokens", r"$\mathit{Tokens}$ de entrada (mil)", 0),
                                      (eixos[1], "custo", r"Custo estimado (US\$)", 2)):
        maximo = max(v[medida] for _, vs in linhas for v in vs.values() if v)
        for i, (_, valores) in enumerate(linhas):
            for j, c in enumerate(ESTRATEGIAS):
                y = i + (j - 1) * altura
                if valores[c]:
                    ax.barh(y, valores[c][medida], height=altura, color=CINZAS[c],
                            edgecolor="black", linewidth=0.4)
                else:
                    ax.text(maximo * 0.01, y, "–", va="center", ha="left", fontsize=9, color="black")
        ax.set_title(titulo, fontsize=9)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _, k=casas: numero(v, k)))
        ax.grid(axis="x", color="0.85", linewidth=0.5)
        ax.set_axisbelow(True)
        for lado in ("top", "right"):
            ax.spines[lado].set_visible(False)
    eixos[0].set_yticks(range(len(linhas)), [nome for nome, _ in linhas], fontsize=8,
                        fontfamily="Latin Modern Mono")
    eixos[0].invert_yaxis()
    for ax in eixos:
        ax.tick_params(axis="y", length=0)
    fig.legend(handles=[matplotlib.patches.Patch(facecolor=CINZAS[c], edgecolor="black", linewidth=0.4,
                                                 label=NOMES[c]) for c in ESTRATEGIAS],
               loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(saida)
    plt.close(fig)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    saida = Path(argv[0])
    saida.mkdir(parents=True, exist_ok=True)
    resumo = experiment_summary(PASTA)
    grafico_tokens(resumo, saida / "tokens-por-tentativa.pdf")
    grafico_esforco(resumo, saida / "esforco-por-funcao.pdf")
    print(f"Gráficos gravados em {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
