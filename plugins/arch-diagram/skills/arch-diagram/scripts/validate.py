"""Check single-line Unicode frames and arrows in a diagram read from stdin."""
import sys
import unicodedata


def validate(text):
    cells = {}
    for y, line in enumerate(text.splitlines(), 1):
        x = 1
        for char in line:
            if char == "\t":
                raise ValueError(f"line {y}: use spaces instead of tabs")
            if unicodedata.combining(char):
                continue
            cells[x, y] = char
            x += 2 if unicodedata.east_asian_width(char) in "WF" else 1

    # A frame may have junctions along any edge. Free-standing lines can
    # end at labels, so only follow complete sides from the top left.
    def end(x, y, dx, dy, through, corner):
        while True:
            x, y = x + dx, y + dy
            char = cells.get((x, y), " ")
            if char == corner:
                return x, y
            if char not in through:
                raise ValueError(f"line {y}, column {x}: broken frame, expected a line or {corner}")

    stems = {"▶": (-1, 0, "─├┬┴┼"), "◀": (1, 0, "─┤┬┴┼"),
             "▼": (0, -1, "│┬├┤┼"), "▲": (0, 1, "│┴├┤┼")}
    for (x, y), char in cells.items():
        if char == "┌":
            right, _ = end(x, y, 1, 0, "─┬┴┼", "┐")
            _, bottom = end(x, y, 0, 1, "│├┤┼", "└")
            if end(right, y, 0, 1, "│├┤┼", "┘") != end(x, bottom, 1, 0, "─┬┴┼", "┘"):
                raise ValueError(f"line {y}, column {x}: mismatched frame sides")
        elif char in stems:
            dx, dy, valid = stems[char]
            if cells.get((x + dx, y + dy), " ") not in valid:
                raise ValueError(f"line {y}, column {x}: disconnected {char}")


if __name__ == "__main__":
    try:
        validate(sys.stdin.read())
    except ValueError as error:
        sys.exit(str(error))
