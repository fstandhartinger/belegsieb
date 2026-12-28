"""UBL, CII and ZUGFeRD: parsing, arithmetic and XML against the visible PDF. All data invented."""
import asyncio, io, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parents[2]))
from app.engine import check, docs

def cii(gross="1475.60", tax="235.60", iban="DE89370400440532013000", num="RE-77"):
    return f'''<?xml version="1.0" encoding="UTF-8"?><rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>
<rsm:ExchangedDocument><ram:ID>{num}</ram:ID><ram:TypeCode>380</ram:TypeCode><ram:IssueDateTime><udt:DateTimeString format="102">20261112</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction><ram:IncludedSupplyChainTradeLineItem><ram:AssociatedDocumentLineDocument><ram:LineID>1</ram:LineID></ram:AssociatedDocumentLineDocument><ram:SpecifiedTradeProduct><ram:Name>Schreibtisch 160x80</ram:Name></ram:SpecifiedTradeProduct><ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>620.00</ram:ChargeAmount></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement><ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="H87">2</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery><ram:SpecifiedLineTradeSettlement><ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>1240.00</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation></ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>
<ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>Müller Bürotechnik GmbH</ram:Name><ram:PostalTradeAddress><ram:PostcodeCode>80331</ram:PostcodeCode><ram:LineOne>Hauptstr. 5</ram:LineOne><ram:CityName>München</ram:CityName><ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress><ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">DE999999995</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty><ram:BuyerTradeParty><ram:Name>Schreinerei Huber GmbH</ram:Name><ram:PostalTradeAddress><ram:PostcodeCode>94032</ram:PostcodeCode><ram:LineOne>Dorfstr. 2</ram:LineOne><ram:CityName>Passau</ram:CityName><ram:CountryID>DE</ram:CountryID></ram:PostalTradeAddress></ram:BuyerTradeParty></ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeDelivery><ram:ActualDeliverySupplyChainEvent><ram:OccurrenceDateTime><udt:DateTimeString format="102">20261110</udt:DateTimeString></ram:OccurrenceDateTime></ram:ActualDeliverySupplyChainEvent></ram:ApplicableHeaderTradeDelivery>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode><ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode><ram:PayeePartyCreditorFinancialAccount><ram:IBANID>{iban}</ram:IBANID></ram:PayeePartyCreditorFinancialAccount></ram:SpecifiedTradeSettlementPaymentMeans><ram:ApplicableTradeTax><ram:CalculatedAmount>{tax}</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode><ram:BasisAmount>1240.00</ram:BasisAmount><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>19</ram:RateApplicablePercent></ram:ApplicableTradeTax>
<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:LineTotalAmount>1240.00</ram:LineTotalAmount><ram:TaxBasisTotalAmount>1240.00</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">{tax}</ram:TaxTotalAmount><ram:GrandTotalAmount>{gross}</ram:GrandTotalAmount><ram:DuePayableAmount>{gross}</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation></ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>'''

def ubl(tax="235.60"):
    return f'''<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"><cbc:ID>UBL-9</cbc:ID><cbc:IssueDate>2026-11-12</cbc:IssueDate><cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
<cac:AccountingSupplierParty><cac:Party><cac:PostalAddress><cbc:StreetName>Hauptstr. 5</cbc:StreetName><cbc:CityName>München</cbc:CityName><cbc:PostalZone>80331</cbc:PostalZone><cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country></cac:PostalAddress><cac:PartyTaxScheme><cbc:CompanyID>DE999999995</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme><cac:PartyLegalEntity><cbc:RegistrationName>Müller Bürotechnik GmbH</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>
<cac:AccountingCustomerParty><cac:Party><cac:PostalAddress><cbc:StreetName>Dorfstr. 2</cbc:StreetName><cbc:CityName>Passau</cbc:CityName><cbc:PostalZone>94032</cbc:PostalZone><cac:Country><cbc:IdentificationCode>DE</cbc:IdentificationCode></cac:Country></cac:PostalAddress><cac:PartyLegalEntity><cbc:RegistrationName>Schreinerei Huber GmbH</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingCustomerParty>
<cac:Delivery><cbc:ActualDeliveryDate>2026-11-10</cbc:ActualDeliveryDate></cac:Delivery><cac:PaymentMeans><cbc:PaymentMeansCode>58</cbc:PaymentMeansCode><cac:PayeeFinancialAccount><cbc:ID>DE89370400440532013000</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans>
<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">{tax}</cbc:TaxAmount><cac:TaxSubtotal><cbc:TaxableAmount currencyID="EUR">1240.00</cbc:TaxableAmount><cbc:TaxAmount currencyID="EUR">{tax}</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>19</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal>
<cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="EUR">1240.00</cbc:LineExtensionAmount><cbc:TaxExclusiveAmount currencyID="EUR">1240.00</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID="EUR">1475.60</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">1475.60</cbc:PayableAmount></cac:LegalMonetaryTotal>
<cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity unitCode="H87">2</cbc:InvoicedQuantity><cbc:LineExtensionAmount currencyID="EUR">1240.00</cbc:LineExtensionAmount><cac:Item><cbc:Name>Schreibtisch</cbc:Name></cac:Item><cac:Price><cbc:PriceAmount currencyID="EUR">620.00</cbc:PriceAmount></cac:Price></cac:InvoiceLine></Invoice>'''

TEXT = ["Müller Bürotechnik GmbH, Hauptstraße 5, 80331 München", "USt-IdNr. DE999999995", "Schreinerei Huber GmbH, Dorfstraße 2, 94032 Passau", "Rechnungsnummer: RE-77", "Rechnungsdatum: 12.11.2026", "Leistungsdatum: 10.11.2026", "1  Schreibtisch   2 Stk   620,00   1.240,00", "Nettobetrag   1.240,00 EUR", "zzgl. 19 % USt   235,60 EUR", "Rechnungsbetrag   1.475,60 EUR", "IBAN DE89 3704 0044 0532 0130 00"]

def pdf(xml, name="factur-x.xml"):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter(); p = w.add_blank_page(595, 842); s = DecodedStreamObject()
    s.set_data(("BT /F1 11 Tf 50 780 Td 18 TL " + " ".join("(" + t.replace("(", "").replace(")", "") + ") Tj T*" for t in TEXT) + " ET").encode("cp1252"))
    f = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    p[NameObject("/Contents")] = w._add_object(s); p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(f)})})
    if xml: w.add_attachment(name, xml.encode())
    b = io.BytesIO(); w.write(b); return b.getvalue()

def run(name, data):
    async def go():
        d = await docs.load(name, data); r = await check.check(d["text"], d["xml"], d["kind"], d["ocr"], "de", use_model=False); return d, r, {x["key"]: x["status"] for x in r["findings"] if x["source"] == "rule"}
    return asyncio.run(go())
bad = lambda k: {x for x, v in k.items() if v == "fail"}

def test_cii_ok():
    d, r, k = run("a.xml", cii().encode()); f = r["fields"]
    assert d["kind"] == "xrechnung" and (f["number"], f["date"], f["service_date"], f["gross"], f["iban"], f["vat_id"], f["supplier"]) == ("RE-77", "2026-11-12", "2026-11-10", "1475.60", "DE89370400440532013000", "DE999999995", "Müller Bürotechnik GmbH") and not bad(k), k
def test_cii_wrong_tax(): assert bad(run("a.xml", cii(tax="253.60", gross="1493.60").encode())[2]) == {"vat"}
def test_ubl():
    assert not bad(run("a.xml", ubl().encode())[2]); assert "vat" in bad(run("a.xml", ubl("253.60").encode())[2])
def test_zugferd_match():
    d, r, k = run("a.pdf", pdf(cii())); assert d["kind"] == "zugferd" and not bad(k), k
@pytest.mark.parametrize("kw", [{"gross": "1475.00"}, {"iban": "DE02120300000000202051"}, {"num": "RE-78"}])
def test_zugferd_mismatch(kw):
    d, r, k = run("a.pdf", pdf(cii(**kw))); assert r["verdict"] == "block" and any("XML" in x["message"] for x in r["findings"] if x["status"] == "fail"), [x for x in r["findings"] if x["status"] != "ok"]
def test_plain_pdf(): assert run("a.pdf", pdf(None))[0]["kind"] == "pdf"

def lines(xml):
    return run("a.xml", xml.encode())[2]
def swap(s, a, b): assert a in s, a; return s.replace(a, b, 1)
def test_price_basis_line_discount_second_currency():
    import re
    x = cii(); price = re.search(r"<ram:NetPriceProductTradePrice><ram:ChargeAmount>([\d.]+)</ram:ChargeAmount>", x)
    per2 = swap(x, price[0], price[0].replace(price[1], f"{2 * float(price[1]):.2f}") + '<ram:BasisQuantity unitCode="H87">2</ram:BasisQuantity>'); assert lines(per2)["items"] == "ok"
    assert lines(swap(x, price[0], price[0].replace(price[1], f"{2 * float(price[1]):.2f}")))["items"] == "fail"
    pays = lines(swap(x, '<ram:TaxTotalAmount currencyID="EUR">', '<ram:TaxTotalAmount currencyID="PLN">1001.30</ram:TaxTotalAmount><ram:TaxTotalAmount currencyID="EUR">')); assert pays["vat"] == "ok" and pays["gross"] == "ok"
    u = ubl(); p = re.search(r'<cbc:PriceAmount currencyID="EUR">([\d.]+)<', u); up = swap(u, p[0], p[0].replace(p[1], f"{float(p[1]) + 50:.2f}")); assert lines(up)["items"] == "fail"
    ok = swap(up, '</cbc:LineExtensionAmount><cac:Item>', '</cbc:LineExtensionAmount><cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator><cbc:Amount currencyID="EUR">100.00</cbc:Amount></cac:AllowanceCharge><cac:Item>'); assert lines(ok)["items"] == "ok"
    two = swap(u, "<cac:TaxTotal>", '<cac:TaxTotal><cbc:TaxAmount currencyID="PLN">1001.30</cbc:TaxAmount></cac:TaxTotal><cac:TaxTotal>'); assert lines(two)["vat"] == "ok" and lines(two)["gross"] == "ok"
