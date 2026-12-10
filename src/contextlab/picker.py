"""Seleção interativa de funções no terminal, sem dependências além da biblioteca padrão.

O estado (filtro, cursor, marcados) fica em Picker, que não toca o terminal; assim o
comportamento é testável alimentando teclas. pick() liga esse estado ao terminal.
"""
from __future__ import annotations

import re
import sys

WINDOW = 15


class Cancelled(Exception):
    pass


class Picker:
    def __init__(self, labels: list[str]):
        self.labels = labels
        self.query = ""
        self.cursor = 0
        self.marked: set[int] = set()

    @property
    def visible(self) -> list[int]:
        words = self.query.lower().split()
        return [i for i, label in enumerate(self.labels) if all(w in label.lower() for w in words)]

    def handle(self, key: str) -> list[int] | None:
        """Aplica uma tecla; devolve os índices escolhidos ao confirmar."""
        visible = self.visible
        if key in ("\r", "\n"):
            if self.marked:
                return sorted(self.marked)
            return [visible[self.cursor]] if visible else None
        if key in ("\x03", "\x1b"):
            raise Cancelled
        if key in ("up", "\x10"):
            self.cursor = max(self.cursor - 1, 0)
        elif key in ("down", "\x0e"):
            self.cursor = min(self.cursor + 1, max(len(visible) - 1, 0))
        elif key == "pageup":
            self.cursor = max(self.cursor - WINDOW, 0)
        elif key == "pagedown":
            self.cursor = min(self.cursor + WINDOW, max(len(visible) - 1, 0))
        elif key == " ":
            if visible:
                self.marked ^= {visible[self.cursor]}
        elif key == "\t":
            # Marca ou desmarca todos os itens do filtro atual.
            shown = set(visible)
            self.marked = self.marked - shown if shown <= self.marked else self.marked | shown
        elif key in ("\x7f", "\b"):
            self.query = self.query[:-1]
            self.cursor = 0
        elif len(key) == 1 and key.isprintable():
            self.query += key
            self.cursor = 0
        return None

    def lines(self) -> list[str]:
        visible = self.visible
        start = min(max(self.cursor - WINDOW // 2, 0), max(len(visible) - WINDOW, 0))
        rows = [f"Filtro: {self.query}_   ({len(visible)} de {len(self.labels)}; {len(self.marked)} marcada(s))"]
        for position in range(start, min(start + WINDOW, len(visible))):
            index = visible[position]
            pointer = "›" if position == self.cursor else " "
            box = "[x]" if index in self.marked else "[ ]"
            rows.append(f"{pointer} {box} {self.labels[index]}")
        if not visible:
            rows.append("  Nenhuma função com esse filtro.")
        rows.append("Digite para filtrar · ↑↓ mover · Espaço marca · Tab marca o filtro · Enter confirma · Esc sai")
        return rows


def _read_key(descriptor: int) -> str:
    """Lê uma tecla direto do terminal; setas e Page Up/Down chegam como sequências."""
    import os
    import select
    data = os.read(descriptor, 1)
    if data != b"\x1b":
        while data and data[0] >= 0xC0 and len(data) < 4:  # caractere UTF-8 com vários bytes
            try:
                return data.decode()
            except UnicodeDecodeError:
                data += os.read(descriptor, 1)
        return data.decode(errors="ignore")
    sequence = b""
    while select.select([descriptor], [], [], 0.05)[0] and len(sequence) < 8:
        sequence += os.read(descriptor, 1)
        if sequence[-1:].isalpha() or sequence.endswith(b"~"):
            break
    return {b"[A": "up", b"OA": "up", b"[B": "down", b"OB": "down",
            b"[5~": "pageup", b"[6~": "pagedown", b"": "\x1b"}.get(sequence, "")


def pick(labels: list[str], title: str) -> list[int]:
    """Lista navegável com filtro e marcação múltipla; exige um terminal POSIX."""
    import termios
    import tty
    stream, out = sys.stdin, sys.stdout
    state = Picker(labels)
    descriptor = stream.fileno()
    saved = termios.tcgetattr(descriptor)
    drawn = 0
    try:
        tty.setcbreak(descriptor)
        out.write("\x1b[?25l" + title + "\n")
        while True:
            if drawn:
                out.write(f"\x1b[{drawn}F")
            rows = state.lines()
            out.write("".join("\x1b[2K" + row[:out_width()] + "\n" for row in rows))
            out.write("\x1b[J")
            out.flush()
            drawn = len(rows)
            result = state.handle(_read_key(descriptor))
            if result is not None:
                return result
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, saved)
        out.write("\x1b[?25h")
        out.flush()


def out_width() -> int:
    import shutil
    return max(shutil.get_terminal_size((100, 20)).columns - 1, 20)


def parse_answer(answer: str, labels: list[str], keys: list[str]) -> list[int]:
    """Alternativa em texto: números, intervalos (3-5), nomes de função ou arquivo:função."""
    chosen: list[int] = []
    for part in [p.strip() for p in re.split(r"[,\s]+", answer) if p.strip()]:
        if re.fullmatch(r"\d+-\d+", part):
            first, last = map(int, part.split("-"))
            found = list(range(first - 1, last))
        elif part.isdecimal():
            found = [int(part) - 1]
        else:
            found = [i for i, key in enumerate(keys) if key == part or key.split(":")[-1] == part
                     or key.endswith("/" + part)]
            if len(found) > 1:
                options = ", ".join(str(i + 1) for i in found)
                raise ValueError(f"{part} aparece em mais de um arquivo (opções {options}); use o número ou arquivo:função.")
        if not found or any(i < 0 or i >= len(labels) for i in found):
            raise ValueError(f"Opção não encontrada: {part}")
        chosen.extend(i for i in found if i not in chosen)
    if not chosen:
        raise ValueError("Escolha ao menos uma função.")
    return chosen
