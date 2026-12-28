"""Isolated helper: PDF on stdin, embedded e-invoice XML (ZUGFeRD / Factur-X / XRechnung) on stdout."""
import io, sys
from pypdf import PdfReader
try:
    r = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
    for name, blobs in r.attachments.items():
        if name.lower() in ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "zugferd_invoice.xml") or name.lower().endswith(".xml"):
            b = blobs[0] if isinstance(blobs, list) else blobs
            if len(b) < 4_000_000 and (b"CrossIndustryInvoice" in b or b"CrossIndustryDocument" in b or b"urn:oasis:names:specification:ubl" in b):
                sys.stdout.buffer.write(b); break
except Exception:
    sys.exit(4)
