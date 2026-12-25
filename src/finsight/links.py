"""
Links to the filings, used by BOTH the website's API (api.py) and the MCP server (mcp_server.py),
so a citation opens the same PDF page everywhere.
"""

from finsight.ingest import FILES

# (ticker, quarter) -> the PDF file name and the official web address, from ingest.py's FILES list.
FILINGS = {(ticker, quarter): (file_name, source_url) for file_name, ticker, quarter, source_url in FILES}


def filing_url(ticker, quarter, page, api_url=""):
    # A link that opens the filing at the right page. "#page=7" tells the browser's PDF viewer which page to show.
    #   - if the official address is the PDF itself, link straight to the company's website
    #   - otherwise (it's only an "investor relations" page), link to our own copy of that PDF (/filings/...)
    # api_url: put in front of our own links. The website adds it itself, so it passes "" (a relative link);
    # MCP answers are read outside our website, so they need the full address.
    file_name, source_url = FILINGS.get((ticker, quarter), (None, None))
    if source_url and source_url.lower().endswith(".pdf"):
        return f"{source_url}#page={page}"
    if file_name:
        return f"{api_url}/filings/{file_name}#page={page}"
    return None
