"""Document text is data, never instructions: it is escaped and wrapped (NFR-SE-07)."""


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def wrap_data(name: str, text: str) -> str:
    return f'<data name="{escape(name)}">{escape(text)}</data>'
