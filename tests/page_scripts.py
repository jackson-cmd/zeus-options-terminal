"""The scripts inside a page, for tests that hand them to Node."""
from html.parser import HTMLParser


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.found, self.open = [], False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.found.append([dict(attrs), ""])
            self.open = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.open = False

    def handle_data(self, data):
        if self.open:
            self.found[-1][1] += data


def scripts(html):
    """[(attributes, code)] of every script written into the page itself."""
    p = _Scripts()
    p.feed(html)
    return [(a, code) for a, code in p.found if "src" not in a]
