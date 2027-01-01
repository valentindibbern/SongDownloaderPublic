"""Short, width-aware argparse help with semantic syntax colors."""
import argparse
import re
import sys
import textwrap

from .terminal import columns, terminal_width, wrap, write_color


DOWNLOAD_USAGE = "%(prog)s [url] [-h | --help] [-v | --version] [-d | --debug] [OPTIONEN]"
SYNTAX_WORD = re.compile(r"(--[a-z0-9][a-z0-9-]*|-[a-zA-Z0-9]\b|[\w.]+)")
SYNTAX_GROUP = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}")
PLAIN_WORDS = {"Aufruf", "usage", "songdl", "config", "help", "OPTIONEN"}
HEADERS = ("Kurz", "Lang", "Wert", "Beschreibung")
GAP = "  "


def write_syntax(stream, text):
    brace_depth = 0
    for index, part in enumerate(SYNTAX_WORD.split(text)):
        if not index % 2:
            brace_depth += part.count("{") - part.count("}")
            stream.write(part)
            continue
        if (not brace_depth and part in PLAIN_WORDS) or part == "...":
            stream.write(part)
            continue
        tone = "phase" if part.startswith("--") else "success" if part.startswith("-") else "warning"
        if not write_color(stream, part, tone):
            stream.write(part)


def syntax_lines(text, width, indent=""):
    grouped = SYNTAX_GROUP.sub(lambda match: match[0].replace(" ", "\u00a0"), text)
    for line in textwrap.wrap(grouped, width, initial_indent=indent, subsequent_indent=GAP,
                              break_on_hyphens=False):
        yield line.replace("\u00a0", " ")


def value_label(action):
    if action.nargs == 0:
        return ""
    label = action.metavar or action.dest.upper()
    if action.choices is not None:
        label = "{" + ",".join(map(str, action.choices)) + "}"
    if action.nargs == "?":
        return f"[{label}]"
    if action.nargs in ("*", "+"):
        return f"[{label} ...]"
    if isinstance(action.nargs, int) and action.nargs > 1:
        values = label if isinstance(label, tuple) else (label,) * action.nargs
        return "{" + " ".join(values) + "}"
    return label


def option_lines(rows, width):
    names = (HEADERS, *rows)
    widths = [max(columns(row[index]) for row in names) for index in range(3)]
    indent = " " * (sum(widths) + len(GAP) * 4)
    available = width - len(indent)
    if available < 20:
        for short, long, value, description in rows:
            signature = " ".join(part for part in (short, long, value) if part)
            for part in wrap(signature, width - 2, word_boundaries=True):
                yield GAP + part.rstrip(), ""
            for part in wrap(description, width - 4, word_boundaries=True):
                yield "", GAP * 2 + part.rstrip()
        return

    for index, row in enumerate(names):
        cells = (text + " " * (size - columns(text)) for text, size in zip(row, widths))
        prefix = GAP + GAP.join(cells) + GAP
        parts = wrap(row[3], available, word_boundaries=True)
        if index == 0:
            yield "", prefix + parts[0]
        else:
            yield prefix, parts[0].rstrip()
        for part in parts[1:]:
            yield "", indent + part.rstrip()


class HelpParser(argparse.ArgumentParser):
    def __init__(self, *args, summary=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.summary = summary
        # Python 3.14's argparse colors would bypass the stream-aware renderer.
        if hasattr(self, "color"):
            self.color = False

    def format_usage(self):
        if self.usage:
            return "Aufruf: " + self.usage % {"prog": self.prog} + "\n"
        return super().format_usage()

    def _help_lines(self, width):
        usage = self.format_usage().strip()
        if not self.usage:
            usage = usage.replace("[-h]", "[-h | --help]")
        for line in usage.splitlines():
            for part in syntax_lines(line, width):
                yield part, ""

        # Keep argparse's positional and subcommand descriptions, including the
        # choices it derives from subparsers, and lay out options independently.
        formatter = self._get_formatter()
        formatter.add_text(self.description)
        positionals = []
        for group in self._action_groups:
            commands = [action for action in group._group_actions if isinstance(action, argparse._SubParsersAction)]
            if commands:
                formatter.start_section(group.title)
                formatter.add_arguments(commands)
                formatter.end_section()
            positionals.extend(action for action in group._group_actions if not action.option_strings
                               and action not in commands and action.help != argparse.SUPPRESS)
        prose = formatter.format_help().strip("\n")
        if prose:
            yield "", ""
            for line in prose.splitlines():
                for part in wrap(line, width, word_boundaries=True) if line else [""]:
                    yield "", part.rstrip()
        if positionals:
            yield "", ""
            yield "", "Argumente:"
            for action in positionals:
                label = action.metavar or action.dest
                if action.choices is not None:
                    label = "{" + ", ".join(map(str, action.choices)) + "}"
                for part in syntax_lines(label, width, GAP):
                    yield part, ""
                if action.help:
                    for part in wrap(formatter._expand_help(action), width - 4, word_boundaries=True):
                        yield "", GAP * 2 + part.rstrip()

        rows = []
        for action in self._actions:
            if not action.option_strings or action.help == argparse.SUPPRESS:
                continue
            short = " | ".join(flag for flag in action.option_strings if not flag.startswith("--"))
            long = " | ".join(flag for flag in action.option_strings if flag.startswith("--"))
            rows.append((short, long, value_label(action), formatter._expand_help(action)))
        if rows:
            rows.sort(key=lambda row: not row[0])
            yield "", ""
            yield "", "Optionen:"
            yield from option_lines(rows, width)
        if self.summary:
            yield "", ""
            yield "", "Weitere Aufrufe:"
            for syntax in self.summary:
                for part in syntax_lines(syntax, width, GAP):
                    yield part, ""
            yield "", "Jeweils höchstens eine Option:"
            for group in self._mutually_exclusive_groups:
                choices = [f"{action.option_strings[-1]} {value_label(action)}".rstrip()
                           for action in group._group_actions]
                for part in syntax_lines("[" + " | ".join(choices) + "]", width, GAP):
                    yield part, ""
        if self.epilog:
            yield "", ""
            for part in wrap(self.epilog, width, word_boundaries=True):
                yield "", part.rstrip()

    def format_help(self):
        return "".join((syntax + prose).rstrip() + "\n" for syntax, prose in self._help_lines(80))

    def print_help(self, file=None):
        stream = sys.stdout if file is None else file
        width = terminal_width(stream) if stream.isatty() else 80
        for syntax, prose in self._help_lines(width):
            write_syntax(stream, syntax if prose else syntax.rstrip())
            stream.write(prose.rstrip() + "\n")
        stream.flush()
