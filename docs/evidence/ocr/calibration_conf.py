import pymupdf, subprocess, csv, io, statistics, sys
d=pymupdf.open("data/raw/past_papers/908560bd.pdf")
def conf_for(pno):
    pix=d[pno-1].get_pixmap(dpi=200)
    png=f"data/ocr/tmp/p{pno}.png"; pix.save(png)
    out=subprocess.run(["tesseract",png,"-","-l","urd+eng","--psm","6","tsv"],capture_output=True,text=True,env={"OMP_THREAD_LIMIT":"1","PATH":"/usr/bin:/bin"}).stdout
    rows=[r for r in csv.DictReader(io.StringIO(out),delimiter="\t",quoting=csv.QUOTE_NONE) if (r.get("text") or "").strip() and float(r["conf"])>=0]
    confs=[float(r["conf"]) for r in rows]
    return (round(statistics.mean(confs),1) if confs else None), len(confs)
for p in map(int, sys.argv[1:]):
    print(p, conf_for(p), flush=True)
