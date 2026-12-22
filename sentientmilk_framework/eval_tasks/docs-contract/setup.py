import zipfile
from xml.sax.saxutils import escape

PARTS = ["Lease agreement", "Between Dairy Lane Studios Ltd (the Landlord) and Sam Carter (the Tenant).",
         "1. Term. The lease runs from 1 June 2026 to 31 May 2028.", "2. Rent. The rent is 900 EUR a month, due on the first.",
         "3. Notice. Either party ends the lease early by written notice, at least 90 days before the day it ends.",
         "4. Leaving early. A Tenant who ends the lease before its term pays the fee in the table below, and the "
         "deposit of 1 800 EUR is returned within 30 days."]
TABLE = [["Lease ends", "Fee"], ["in the first 6 months", "three months' rent"],
         ["after 6 and up to 12 months", "two months' rent"], ["later", "one month's rent"]]


def paragraph(text):
    return f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>"


cells = "".join("<w:tr>" + "".join(f"<w:tc>{paragraph(cell)}</w:tc>" for cell in row) + "</w:tr>" for row in TABLE)
body = "".join(map(paragraph, PARTS)) + f"<w:tbl>{cells}</w:tbl>" + paragraph("5. Amended on 2 July 2026: the notice in "
                                                                             "clause 3 is 60 days, not 90.")
with zipfile.ZipFile("contract.docx", "w") as file:
    file.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                  'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships'
                  '+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                  'wordprocessingml.document.main+xml"/></Types>')
    file.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                  'relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                  'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    file.writestr("word/document.xml", '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats'
                  f'.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
