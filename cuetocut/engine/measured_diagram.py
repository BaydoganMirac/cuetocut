"""Deterministic teaching diagrams from the scene's checked quantities, never inferred dimensions."""

import re

from . import claims, schematic

NAMES = {"comparison":"Karşılaştırma", "scale":"Ortak ölçek", "section":"Dairesel kesit", "timeline":"Yıllara göre değişim"}
LENGTH = {"nm", "mm", "cm", "m", "km"}
YEAR = re.compile(r"(?:19|20)\d{2}")


def timed_event(shot):
    text = " ".join([shot.get("visual",""), shot.get("motion","")]).casefold()
    return (not YEAR.search(text)
            and bool(re.search(r"\b(?:stopwatch|timer|countdown|elapsed time|kronometre\w*|sayaç\w*|geri sayım)\b",text)))


def mode(shot):
    direction = " ".join([shot.get("visual",""), shot.get("motion","")]).casefold()
    if re.search(r"\b(?:tube|pipe|boru|hollow cylinder)\b", direction) and re.search(
            r"cross[ -]?section|kesit", direction):
        return "section"
    if re.search(r"\b(?:timeline chart|year.by.year|yearly chart|yıllara göre|zaman grafiği)\b", direction):
        if (shot.get("render_method") in ("web", "three")
                and not YEAR.search(direction)
                and (timed_event(shot) or re.search(r"\b(?:seconds?|milliseconds?|saniye\w*)\b", direction))):
            return None
        return "timeline"
    if re.search(r"\b(?:length comparison|common scale|to.scale lengths|ortak ölçek|uzunluk karşılaştırması)\b", direction):
        return "scale"
    if re.search(r"\b(?:bar (?:graph|chart)|comparison bars|çubuk grafik|sütun grafik)", direction):
        return "comparison"


def diameter(text):
    roles = [role for role, pattern in (("inner",r"\b(?:iç çap|inner diameter|inside diameter)"),
                                         ("outer",r"\b(?:dış çap|outer diameter|outside diameter)"))
             if re.search(pattern,text,re.I)]
    return roles[0] if len(roles) == 1 else None


def measure(kind, shot, evidence, language, scene):
    values = []
    section_refs = None
    topics = set()
    for line in claims.sentences(shot["narration"]):
        raw = claims.values(line, language)
        years = [n for n, unit in raw if not unit and YEAR.fullmatch(n)]
        points = [(n,u,label) for (n,u),label in raw.items() if u]
        if points:
            topics.update(claims.subjects(line))
        for number, unit, label in points:
            matches = [r for r in evidence if r["scene"] == scene and r["source"] in shot["references"]
                       and r["statement"] == line and label in r["values"]
                       and (number,unit) in claims.values(r["quote"])]
            if not matches:
                claims.fail(scene,"Çizimdeki ölçü için aynı sahnede doğrulanmış bir kaynak gerekli.")
            if (not re.fullmatch(r"\d{1,8}(?:\.\d{1,4})?", number) or float(number) <= 0
                    or unit not in (LENGTH if kind in {"section","scale"} else LENGTH | {"kW","W","kg","g","L","rpm","Nm","hp","Hz","%","cc"})):
                claims.fail(scene,"Bu ölçü ortak ölçekte güvenle gösterilemiyor.")
            tag = ""
            if kind == "timeline":
                if (len(points) != 1 or len(years) != 1 or
                        not any(years[0] in r["values"] and set(claims.values(r["quote"])) == {(years[0],""),(number,unit)}
                                for r in matches)):
                    claims.fail(scene,"Her yılı ve karşılığındaki tek değeri birlikte, ayrı bir kaynak cümlesiyle doğrula.")
                tag = years[0]
            if kind == "section":
                tag = diameter(line)
                sources = {r["source"] for r in matches if diameter(r["quote"]) == tag and len(claims.values(r["quote"])) == 1}
                section_refs = sources if section_refs is None else section_refs.intersection(sources)
                if len(points) != 1 or not tag or not section_refs:
                    claims.fail(scene,"Kesit için iç ve dış çap aynı kaynakta ayrı ayrı doğrulanmalı.")
            text = label.replace(".",",") if language == "tr" else label
            if language == "tr" and unit == "%":
                text = "%" + text.removesuffix(" %")
            values.append(dict(value=float(number), label=text, unit=unit, tag=tag))
    if kind in {"comparison","timeline"} and any(
            len(topics.intersection(pair)) > 1 for pair in (
                {"charging","engine"},{"seat","wheelbase"},{"loaded","empty"},{"average","minimum","maximum"})):
        claims.fail(scene,"Grafikte aynı özelliğin aynı koşullardaki ölçümlerini karşılaştır.")
    if len(values) not in (2,3) or len({v["unit"] for v in values}) != 1:
        claims.fail(scene,"Aynı birimde iki veya üç ölçü seç. Farklı birimleri ayrı planlara taşı.")
    if min(v["value"] for v in values) < .04 * max(v["value"] for v in values):
        claims.fail(scene,"Ölçüler aynı grafikte okunamayacak kadar farklı. Ayrı planlar kullan.")
    if kind == "timeline":
        if len({v["tag"] for v in values}) != len(values):
            claims.fail(scene,"Aynı yıl için birden çok farklı değer gösterilemez.")
        if values != sorted(values,key=lambda item:item["tag"]):
            claims.fail(scene,"Grafiğin anlatımını eski yıldan yeni yıla sırala.")
    if kind == "section":
        values.sort(key=lambda item:item["value"])
        if [v["tag"] for v in values] != ["inner","outer"] or values[0]["value"] >= values[1]["value"]:
            claims.fail(scene,"Dış çap iç çaptan büyük olmalı.")
    return values


def design(kind, values, language, moving):
    layers = []
    def add(shape, color, points, end=(), text=""):
        def coords(raw):
            return [{"x":x,"y":y} for x,y in raw]
        layers.append(dict(shape=shape,color=color,points=coords(points),
                           end_points=coords(end) if moving else [],text=text))

    def label(x, y, text):
        add("label","ink",[(x,y)],text=text)

    if kind == "section":
        label(350,222,"Şematik kesit" if language=="tr" else "Schematic section")
        # A concentric ring is a teaching diagram, not a reconstruction of the actual part.
        inner, outer = values
        radius = 195 * inner["value"] / outer["value"]
        add("ellipse","teal",[(155,360),(545,750)])
        add("ellipse","paper",[(350-radius,555-radius),(350+radius,555+radius)])
        label(350,277,("Dış çap " if language=="tr" else "Outer diameter ") + outer["label"])
        add("dimension","ink",[(155,326),(545,326)])
        for x in (155,545):
            add("dashed_line","outline",[(x,344),(x,555)])
        if radius >= 20:
            add("dimension","ink",[(350-radius,555),(350+radius,555)])
        label(350,853,("İç çap " if language=="tr" else "Inner diameter ") + inner["label"])
        add("arrow","orange",[(350,811),(350,759)],[(350,811),(350,555+radius)])
    else:
        maximum = max(v["value"] for v in values)
        for i, value in enumerate(values):
            y = (380 if len(values)==2 else 290) + i*(300 if len(values)==2 else 220)
            x = 86 + 505 * value["value"]/maximum
            color = "teal" if i != len(values)-1 else "orange"
            title = (value["tag"] + "   ·   " if value["tag"] else "") + value["label"]
            label(338,y,title)
            if kind == "scale":
                add("dimension","ink",[(86,y+66),(x,y+66)])
                add("line",color,[(86,y+102),(x,y+102)])
                add("ellipse",color,[(78,y+94),(94,y+110)],[(x-8,y+94),(x+8,y+110)])
            else:
                add("rectangle","pale",[(86,y+40),(591,y+102)])
                add("rectangle",color,[(86,y+40),(x,y+102)])
                add("line","ink",[(86,y+31),(86,y+111)],[(x,y+31),(x,y+111)])
    return dict(suitable=True,background="paper",ending="hold_last_pose",layers=layers)


def plan(shot, evidence, language, scene, moving):
    kind = mode(shot)
    if not kind:
        return None
    values = measure(kind, shot, evidence, language, scene)
    drawing = design(kind, values, language, moving)
    checked = " ".join(text for row in evidence if row["scene"] == scene and row["source"] in shot["references"]
                       for text in row["values"])
    if not schematic.validated(drawing,checked,moving,language):
        claims.fail(scene,"Teknik çizimde yazı veya hareket güvenli sınırların dışına çıkıyor.")
    return kind, drawing
