"""Create a minimal Excel intake template without active spreadsheet content."""
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile

HEADERS = (
    "official_id", "official_title", "arabic_label", "party_ids", "instrument_types",
    "signature_date", "entry_into_force", "legal_status", "official_record_url",
    "official_document_url", "version", "verification_notes",
)
OFFICE = "http://schemas.openxmlformats.org"
SPREADSHEET = OFFICE + "/spreadsheetml/2006/main"
REL = OFFICE + "/officeDocument/2006/relationships"
PACKAGE = OFFICE + "/package/2006/relationships"


def workbook():
    output = BytesIO()
    cells = "".join(f'<c r="{chr(65+i)}1" t="inlineStr"><is><t>{escape(header)}</t></is></c>'
                    for i, header in enumerate(HEADERS))
    members = {
        "[Content_Types].xml": f'<Types xmlns="{OFFICE}/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>',
        "_rels/.rels": f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{SPREADSHEET}" xmlns:r="{REL}"><sheets><sheet name="Intake" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE}"><Relationship Id="rId1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{SPREADSHEET}"><sheetData><row r="1">{cells}</row></sheetData></worksheet>',
    }
    from zipfile import ZipInfo
    with ZipFile(output,"w") as archive:
        for name, data in members.items():
            archive.writestr(ZipInfo(name),data)
    return output.getvalue()
