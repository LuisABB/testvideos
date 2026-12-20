"""Resume raw_reports.json de baseline_true y baseline_false. Solo lectura de resultados; no toca el puntaje."""
import csv, json, statistics as st, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evaluacion"
MODS = ["visual", "commercial", "product", "ai", "audio"]
COMPS = ["hold", "ratio", "slideshow", "zoom", "black", "loop"]
PENAL = {  # motivo documentado en evaluacion/marco21_casos_penalizados.json (id TikTok = nombre del MP4 en FALSE/False)
 "false_01": "7684497442854718740 | Still Frame Content: imagenes estaticas; apelacion rechazada",
 "false_02": "7687468644309208341 | Still Frame Content: presentador y producto en imagenes fijas sobre fondo que no cambia",
 "false_03": "7688988842359049492 | Still Frame Content: imagenes estaticas",
 "false_04": "7694527491192540436 | Still Frame Content: presentador y producto en imagenes fijas sobre fondo que no cambia",
 "false_05": "7696010953292303637 | Still Frame Content: presentador y producto en imagenes fijas sobre fondo que no cambia"}

def rows_for(group):
    d = json.load(open(EV / f"baseline_{group}" / "raw_reports.json"))
    rows = []
    for x in d["results"]:
        r = x["report"]; v = r["modules"]["visual"]
        row = {"id": x["id"], "label": x["label"], "status": x["status"],
               "duration_s": r["metadata"]["duration_s"],
               "global_risk": r["global_risk_score"], "safety_100_minus_risk": round(100 - r["global_risk_score"], 2),
               "global_average": r["global_average"], "visual_severity_peak": r["visual_severity_peak"],
               "category": r["category"], "detector_confidence": r["detector_confidence"]}
        for m in MODS:
            row[f"mod_{m}"] = r["modules"][m]["risk_score"]
            row[f"status_{m}"] = r["modules"][m]["status"]
        for c in COMPS:
            row[f"comp_{c}"] = (v.get("components") or {}).get(c)
        row["static_ratio"] = v.get("static_ratio"); row["repeated_frame_ratio"] = v.get("repeated_frame_ratio")
        row["real_motion_s"] = v.get("real_motion_s"); row["low_variation_s"] = v.get("low_variation_s")
        row["longest_low_variation_s"] = v.get("longest_low_variation_s"); row["shot_count"] = v.get("shot_count")
        row["slideshow"] = v.get("slideshow")
        row["ocr_fragments"] = len(r["modules"]["audio"].get("ocr_fragments") or [])
        row["silent_s"] = (r["modules"]["audio"].get("silence") or {}).get("silent_s")
        row["findings"] = [{"module": f["module"], "type": f["type"], "severity": f["severity"], "start_s": round(f["start_s"], 2),
                            "end_s": round(f["end_s"], 2), "technical_severity": f.get("technical_severity"), "title": f["title"]}
                           for f in r["findings"]]
        row["checks_fired"] = sorted({f"{f['module']}:{f['type']}" for f in r["findings"]})
        row["modules_fired"] = [m for m in MODS if r["modules"][m]["risk_score"] not in (None, 0, 0.0)]
        if group == "false": row["documented_penalty"] = PENAL.get(x["id"], "")
        rows.append(row)
    return rows

def write_group(group, rows):
    out = EV / f"baseline_{group}"
    json.dump(rows, open(out / "results.json", "w"), ensure_ascii=False, indent=1)
    cols = [k for k in rows[0] if k != "findings"]
    with open(out / "results.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(r[k]) if isinstance(r[k], list) else r[k]) for k in cols})

def stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals: return None
    return dict(min=min(vals), max=max(vals), avg=round(st.mean(vals), 2), median=round(st.median(vals), 2))

def fmt(s): return "n/a" if not s else f"{s['min']} / {s['max']} / {s['avg']} / {s['median']}"

def auc(pos, neg):  # P(score_FALSE > score_TRUE), empates 0.5
    t = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(t / (len(pos) * len(neg)), 3)

def best_threshold(t, f):
    best = None
    for th in sorted(set(t + f)):
        # predice FALSE si valor >= th
        tp = sum(v >= th for v in f); tn = sum(v < th for v in t)
        acc = (tp + tn) / (len(t) + len(f))
        if best is None or acc > best[0]: best = (round(acc, 3), th, tp, tn)
    return best

def group_md(group, rows):
    n = len(rows); L = []
    L += [f"# Linea base {group.upper()} ({n} videos)", "",
          "Direccion: `global_risk` es RIESGO (mayor = peor). Seguridad = 100 - riesgo. Datos generados con AI_PROVIDER=none, product skipped (sin fotos de referencia), claims.json/policies.json PLACEHOLDER.", "",
          "## Global", "", "| metrica | min / max / avg / mediana |", "|---|---|",
          f"| global_risk | {fmt(stats([r['global_risk'] for r in rows]))} |",
          f"| seguridad (100-riesgo) | {fmt(stats([r['safety_100_minus_risk'] for r in rows]))} |",
          f"| global_average (antes del max con pico visual) | {fmt(stats([r['global_average'] for r in rows]))} |",
          f"| visual_severity_peak | {fmt(stats([r['visual_severity_peak'] for r in rows]))} |", "",
          "## Por modulo (risk_score)", "", "| modulo | disparo (>0) | min / max / avg / mediana |", "|---|---|---|"]
    for m in MODS:
        vals = [r[f"mod_{m}"] for r in rows]
        fired = sum(1 for v in vals if v not in (None, 0))
        L.append(f"| {m} | {fired}/{n} | {fmt(stats(vals))} |")
    L += ["", "## Componentes visuales (puntos)", "", "| componente | >0 | min / max / avg / mediana |", "|---|---|---|"]
    for c in COMPS:
        vals = [r[f"comp_{c}"] for r in rows]
        L.append(f"| {c} | {sum(1 for v in vals if v)}/{n} | {fmt(stats(vals))} |")
    L += ["", "## Hallazgos (checks) disparados", "", "| check (modulo:tipo) | videos |", "|---|---|"]
    cnt = {}
    for r in rows:
        for c in r["checks_fired"]: cnt[c] = cnt.get(c, 0) + 1
    for c, k in sorted(cnt.items(), key=lambda x: -x[1]): L.append(f"| {c} | {k}/{n} |")
    L += ["", "## Por video", "", "| id | riesgo global | seguridad | promedio | pico visual | modulos>0 | hallazgos |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['global_risk']} | {r['safety_100_minus_risk']} | {r['global_average']} | {r['visual_severity_peak']} | {', '.join(r['modules_fired']) or '-'} | {', '.join(f'{f['module']}:{f['type']}@{f['start_s']}-{f['end_s']}s(sev {f['technical_severity']})' for f in r['findings']) or '-'} |")
        if group == "false": L.append(f"| ↳ penalizacion documentada | {r['documented_penalty']} | | | | | |")
    (EV / f"baseline_{group}" / "summary.md").write_text("\n".join(L) + "\n")

def comparison(T, F):
    L = ["# Comparacion TRUE (13) vs FALSE (5) - linea base sin cambiar el puntaje", "",
         "**Direccion:** `global_risk_score` es RIESGO: 0 = sin alertas, mayor = peor. Seguridad = 100 - riesgo. Meta del dueno: TRUE seguridad > 80 (riesgo < 20) y FALSE seguridad < 50-60 (riesgo > 40-50).", "",
         "## Global", "", "| grupo | riesgo min / max / avg / mediana | seguridad min / max / avg / mediana |", "|---|---|---|"]
    for name, g in (("TRUE", T), ("FALSE", F)):
        L.append(f"| {name} | {fmt(stats([r['global_risk'] for r in g]))} | {fmt(stats([r['safety_100_minus_risk'] for r in g]))} |")
    t = [r["global_risk"] for r in T]; f = [r["global_risk"] for r in F]
    b = best_threshold(t, f)
    L += ["", f"AUC del riesgo global (P(FALSE>TRUE)): **{auc(f, t)}** (0.5 = azar).",
          f"Mejor umbral unico (predice FALSE si riesgo >= u): u={b[1]} -> accuracy {b[0]}, FALSE detectados {b[2]}/5, TRUE aceptados {b[3]}/13.", "",
          "### Contra la meta del dueno", "",
          f"- TRUE con seguridad <= 80 (riesgo >= 20): {sum(v>=20 for v in t)}/13 -> {', '.join(r['id']+f' ({r['global_risk']})' for r in T if r['global_risk']>=20)}",
          f"- FALSE con seguridad < 60 (riesgo > 40): {sum(v>40 for v in f)}/5 -> {', '.join(r['id']+f' ({r['global_risk']})' for r in F if r['global_risk']>40)}",
          f"- FALSE con seguridad < 50 (riesgo > 50): {sum(v>50 for v in f)}/5",
          f"- FALSE con seguridad >= 80 (se colarian como 'buenos'): {sum(v<20 for v in f)}/5 -> {', '.join(r['id']+f' ({r['global_risk']})' for r in F if r['global_risk']<20)}",
          "", "## Por modulo (disparo >0 y riesgo promedio)", "", "| modulo | TRUE disparo | TRUE avg | FALSE disparo | FALSE avg | AUC |", "|---|---|---|---|---|---|"]
    def col(g, k): return [r[k] for r in g]
    for m in MODS:
        tv, fv = col(T, f"mod_{m}"), col(F, f"mod_{m}")
        if all(v is None for v in tv + fv):
            L.append(f"| {m} | skipped | - | skipped | - | - |"); continue
        tt = [v or 0 for v in tv]; ff = [v or 0 for v in fv]
        L.append(f"| {m} | {sum(v>0 for v in tt)}/13 | {round(st.mean(tt),2)} | {sum(v>0 for v in ff)}/5 | {round(st.mean(ff),2)} | {auc(ff, tt)} |")
    L += ["", "## Componentes visuales (puntos)", "", "| componente | TRUE >0 | TRUE avg | FALSE >0 | FALSE avg | AUC |", "|---|---|---|---|---|---|"]
    for c in COMPS:
        tt = [v or 0 for v in col(T, f"comp_{c}")]; ff = [v or 0 for v in col(F, f"comp_{c}")]
        L.append(f"| {c} | {sum(v>0 for v in tt)}/13 | {round(st.mean(tt),2)} | {sum(v>0 for v in ff)}/5 | {round(st.mean(ff),2)} | {auc(ff, tt)} |")
    L += ["", "## Metricas visuales crudas", "", "| metrica | TRUE avg (min-max) | FALSE avg (min-max) | AUC |", "|---|---|---|---|"]
    for k in ["static_ratio", "repeated_frame_ratio", "real_motion_s", "low_variation_s", "longest_low_variation_s", "shot_count", "ocr_fragments", "silent_s", "detector_confidence"]:
        tt = [r[k] or 0 for r in T]; ff = [r[k] or 0 for r in F]
        L.append(f"| {k} | {round(st.mean(tt),2)} ({min(tt)}-{max(tt)}) | {round(st.mean(ff),2)} ({min(ff)}-{max(ff)}) | {auc(ff, tt)} |")
    L += ["", "## Hallazgos (checks) por grupo", "", "| check | TRUE | FALSE |", "|---|---|---|"]
    keys = sorted({c for r in T + F for c in r["checks_fired"]})
    for k in keys:
        L.append(f"| {k} | {sum(k in r['checks_fired'] for r in T)}/13 | {sum(k in r['checks_fired'] for r in F)}/5 |")
    L += ["", "## Por video", "", "| id | riesgo | seguridad | hallazgos |", "|---|---|---|---|"]
    for r in T + F:
        L.append(f"| {r['id']} | {r['global_risk']} | {r['safety_100_minus_risk']} | {', '.join(f'{x['module']}:{x['type']}({x['technical_severity']})' for x in r['findings']) or '-'} |")
    (EV / "baseline_comparison.md").write_text("\n".join(L) + "\n")
    return L

T = rows_for("true"); F = rows_for("false")
write_group("true", T); write_group("false", F); group_md("true", T); group_md("false", F)
print("\n".join(comparison(T, F)))
