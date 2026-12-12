import sys, re, html as _h
from html.parser import HTMLParser

SKIP = {"script", "style", "noscript", "svg", "head"}
BLOCK = {"p","div","section","article","h1","h2","h3","h4","h5","h6","li","tr","pre","br","table","ul","ol","header","footer","nav"}

class T(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0
    def handle_starttag(self, tag, attrs):
        if tag in SKIP: self.skip += 1
        elif tag in BLOCK: self.out.append("\n")
        elif tag in ("td","th"): self.out.append(" | ")
    def handle_endtag(self, tag):
        if tag in SKIP: self.skip = max(0, self.skip - 1)
        elif tag in BLOCK: self.out.append("\n")
    def handle_data(self, data):
        if not self.skip: self.out.append(data)

for path in sys.argv[1:]:
    with open(path, encoding="utf-8", errors="replace") as fh:
        p = T(); p.feed(fh.read())
    txt = "".join(p.out)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n\s*\n+", "\n\n", txt)
    txt = "\n".join(line.strip() for line in txt.splitlines())
    txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
    out = path.rsplit(".", 1)[0] + ".txt"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print(out, len(txt), "chars")
