"""Shoir-IE Excel/Copilot upgrade services.

Provides safe spreadsheet import, the 12 requested Excel-style cleaning functions,
reversible reset support, professional XLSX exports, and helper functions used by
the Streamlit Copilot.
"""
from __future__ import annotations
import csv, io, re, zipfile, html
from datetime import datetime, timezone
from typing import Any, Iterable, Optional, Tuple, Sequence
import pandas as pd
import numpy as np

from shoir_safe_export import chart_text, excel_writer
from shoir_numbers import UNCLEAR, comma_notes, comma_styles, plain_numbers
from shoir_table_checks import duplicated_rows
from shoir_chart_image import chart_html, chart_png
from shoir_search import method_note, recommend
from shoir_tier_capabilities import MODULE_REQUIREMENTS

EXCEL_FUNCTIONS = [
    ("TRIM", "Remove leading/trailing spaces and collapse repeated spaces."),
    ("CLEAN", "Remove non-printing control characters."),
    ("UPPER", "Convert text to uppercase."),
    ("LOWER", "Convert text to lowercase."),
    ("PROPER", "Convert text to title/proper case."),
    ("REMOVE DUPLICATES", "Remove duplicate rows."),
    ("TEXTSPLIT", "Split a text column into multiple columns by a delimiter."),
    ("TEXTJOIN", "Join selected columns into a new column."),
    ("SUBSTITUTE", "Replace text occurrences in selected columns."),
    ("FIND & REPLACE", "Find text and replace it in selected columns."),
    ("VALUE", "Convert numeric-looking text to numbers while protecting ID columns."),
    ("IFERROR", "Replace common Excel error tokens with blank/NA values."),
]

def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name).strip().lower())

def _string_columns(df: pd.DataFrame) -> list[str]:
    return [str(c) for c in df.columns if pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c])]

def align_imported_table(imported: pd.DataFrame, target: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    if imported is None or not isinstance(imported, pd.DataFrame):
        raise ValueError("The uploaded file did not produce a valid table.")
    out = imported.copy(deep=True)
    if out.columns.empty:
        raise ValueError("The uploaded file has no columns.")
    out.columns = [str(c).strip() for c in out.columns]
    if target is None or not isinstance(target, pd.DataFrame) or target.columns.empty:
        return out
    target_cols = list(target.columns)
    normalized = {_norm(c): c for c in out.columns}
    mapping = {}
    for target_col in target_cols:
        source_col = normalized.get(_norm(target_col))
        if source_col is not None:
            mapping[source_col] = target_col
    renamed = out.rename(columns=mapping)
    extras = [c for c in renamed.columns if c not in target_cols]
    for col in target_cols:
        if col not in renamed.columns:
            renamed[col] = pd.NA
    return renamed[target_cols + extras]

def _safe_text_series(s: pd.Series) -> pd.Series:
    return s.map(lambda x: x.strip() if isinstance(x, str) else x)

def excel_trim(df: pd.DataFrame, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c in out.columns: out[c]=out[c].map(lambda x: re.sub(r" +"," ",x).strip() if isinstance(x,str) else x)
    return out

def excel_clean(df: pd.DataFrame, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c in out.columns: out[c]=out[c].map(lambda x: re.sub(r"[\x00-\x1F\x7F]","",x) if isinstance(x,str) else x)
    return out

def excel_upper(df: pd.DataFrame, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c in out.columns: out[c]=out[c].map(lambda x: x.upper() if isinstance(x,str) else x)
    return out

def excel_lower(df: pd.DataFrame, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c in out.columns: out[c]=out[c].map(lambda x: x.lower() if isinstance(x,str) else x)
    return out

def excel_proper(df: pd.DataFrame, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c in out.columns: out[c]=out[c].map(lambda x: x.title() if isinstance(x,str) else x)
    return out

def excel_remove_duplicates(df: pd.DataFrame, subset: Optional[Sequence[str]] = None) -> pd.DataFrame:
    return df.copy(deep=True).drop_duplicates(subset=list(subset) if subset else None, keep="first").reset_index(drop=True)

def excel_textsplit(df: pd.DataFrame, column: str, delimiter: str = ",", maxsplit: int = -1) -> pd.DataFrame:
    if column not in df.columns: raise KeyError(f"Column not found: {column}")
    if not delimiter: raise ValueError("Delimiter must not be empty.")
    out=df.copy(deep=True)
    pieces=out[column].fillna("").astype(str).str.split(delimiter, n=maxsplit if maxsplit >= 0 else -1, expand=True, regex=False)
    width=pieces.shape[1]
    for i in range(width):
        out[f"{column}_{i+1}"]=pieces.iloc[:,i].replace("",pd.NA)
    return out.drop(columns=[column])

def excel_textjoin(df: pd.DataFrame, columns: Sequence[str], delimiter: str = " ", output_column: str = "TextJoin") -> pd.DataFrame:
    cols=[c for c in columns if c in df.columns]
    if not cols: raise ValueError("Choose at least one existing column.")
    out=df.copy(deep=True)
    def join_row(row):
        vals=[str(row[c]).strip() for c in cols if pd.notna(row[c]) and str(row[c]).strip() not in ("","<NA>","nan")]
        return delimiter.join(vals)
    out[output_column]=out.apply(join_row,axis=1)
    return out

def _replace_in_columns(df: pd.DataFrame, old: str, new: str, columns: Optional[Sequence[str]]=None, instance_num: Optional[int]=None) -> pd.DataFrame:
    if old == "": raise ValueError("Find/replace text must not be empty.")
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    for c in cols:
        if c not in out.columns: continue
        def repl(x):
            if not isinstance(x,str): return x
            if instance_num is None:
                return x.replace(old,new)
            start=0; count=0; result=[]
            while True:
                pos=x.find(old,start)
                if pos<0: result.append(x[start:]); break
                result.append(x[start:pos])
                count += 1
                result.append(new if count == instance_num else old)
                start=pos+len(old)
            return "".join(result)
        out[c]=out[c].map(repl)
    return out

def excel_substitute(df: pd.DataFrame, old: str, new: str, columns: Optional[Sequence[str]]=None, instance_num: Optional[int]=None) -> pd.DataFrame:
    return _replace_in_columns(df,old,new,columns,instance_num)

def excel_find_replace(df: pd.DataFrame, find_text: str, replace_text: str, columns: Optional[Sequence[str]]=None) -> pd.DataFrame:
    return _replace_in_columns(df,find_text,replace_text,columns,None)

def _looks_like_identifier(col: str, series: pd.Series) -> bool:
    sample=series.dropna().astype(str).str.strip()
    if sample.empty: return False
    return _norm(col) in {"id","sku","code","zip","zipcode","postalcode","partnumber","empid","employeeid"} or float(sample.str.match(r"^0\d+$").mean()) > .25

def _comma_styles(df: pd.DataFrame) -> list[str]:
    return comma_styles(df,[i for i,c in enumerate(df.columns) if _looks_like_identifier(c,df.iloc[:,i])])

def excel_value(df: pd.DataFrame, columns: Optional[Sequence[str]]=None) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else _string_columns(out)
    styles=_comma_styles(out)
    for c in cols:
        if c not in out.columns or _looks_like_identifier(c,out[c]): continue
        style=styles[list(out.columns).index(c)]
        if style==UNCLEAR: continue
        numeric=pd.to_numeric(plain_numbers(out[c],style),errors="coerce")
        nonblank=out[c].notna() & (out[c].astype("string").str.strip()!="").fillna(False)
        if int(nonblank.sum()) and bool(numeric[nonblank].notna().all()):
            out[c]=numeric
    return out

EXCEL_ERROR_TOKENS=["#N/A","#VALUE!","#DIV/0!","#REF!","#NAME?","#NULL!","#NUM!"]

def excel_iferror(df: pd.DataFrame, columns: Optional[Sequence[str]]=None, replacement=pd.NA) -> pd.DataFrame:
    out=df.copy(deep=True); cols=list(columns) if columns else list(out.columns)
    for c in cols:
        if c in out.columns: out[c]=out[c].replace(EXCEL_ERROR_TOKENS,replacement)
    return out

def auto_clean_dataframe(df: pd.DataFrame) -> Tuple[pd.DataFrame,list]:
    out=df.copy(deep=True); audit=[]
    old_cols=list(out.columns); out.columns=[str(c).strip() for c in out.columns]
    if old_cols != list(out.columns): audit.append({"function":"CLEAN","details":"Normalized column names"})
    if not out.columns.is_unique:
        seen={}; names=[]
        for c in out.columns: seen[c]=seen.get(c,0)+1; names.append(c if seen[c]==1 else f"{c} ({seen[c]})")
        out.columns=names; audit.append({"function":"CLEAN","details":"Numbered columns that had the same name"})
    before=out.copy(deep=True)
    out=excel_clean(out); out=excel_trim(out)
    if not out.equals(before): audit.append({"function":"CLEAN/TRIM","details":"Removed control characters and normalized whitespace"})
    out=excel_iferror(out)
    audit.append({"function":"IFERROR","details":"Replaced standard Excel error tokens"}) if any(v in EXCEL_ERROR_TOKENS for c in out.columns for v in out[c].astype(str).tolist()) else None
    # Equal rows can be separate observations, so they are counted and kept. REMOVE DUPLICATES is there for the user.
    repeated=int(duplicated_rows(out).sum())
    if repeated: audit.append({"function":"REPEATED ROWS","details":f"{repeated} row(s) repeat an earlier row exactly and were kept"})
    before_cols=out.copy(deep=True); out=excel_value(out)
    for note in comma_notes(before_cols,_comma_styles(before_cols),out): audit.append({"function":"COMMAS","details":note})
    if not out.equals(before_cols): audit.append({"function":"VALUE","details":"Converted consistently numeric text columns"})
    return out,audit

def clean_dataframe(df: pd.DataFrame):
    """Backward-compatible name used by the Streamlit application."""
    return auto_clean_dataframe(df)

def apply_excel_function(df: pd.DataFrame, function_name: str, **kwargs) -> Tuple[pd.DataFrame,str]:
    fn=function_name.strip().upper()
    if fn=="TRIM": return excel_trim(df,kwargs.get("columns")),"TRIM applied"
    if fn=="CLEAN": return excel_clean(df,kwargs.get("columns")),"CLEAN applied"
    if fn=="UPPER": return excel_upper(df,kwargs.get("columns")),"UPPER applied"
    if fn=="LOWER": return excel_lower(df,kwargs.get("columns")),"LOWER applied"
    if fn=="PROPER": return excel_proper(df,kwargs.get("columns")),"PROPER applied"
    if fn=="REMOVE DUPLICATES": return excel_remove_duplicates(df,kwargs.get("columns")),"Duplicate rows removed"
    if fn=="TEXTSPLIT": return excel_textsplit(df,kwargs["column"],kwargs.get("delimiter",",")),"TEXTSPLIT applied"
    if fn=="TEXTJOIN": return excel_textjoin(df,kwargs["columns"],kwargs.get("delimiter"," "),kwargs.get("output_column","TextJoin")),"TEXTJOIN applied"
    if fn=="SUBSTITUTE": return excel_substitute(df,kwargs["old"],kwargs.get("new",""),kwargs.get("columns"),kwargs.get("instance_num")),"SUBSTITUTE applied"
    if fn=="FIND & REPLACE": return excel_find_replace(df,kwargs["find_text"],kwargs.get("replace_text",""),kwargs.get("columns")),"FIND & REPLACE applied"
    if fn=="VALUE": return excel_value(df,kwargs.get("columns")),"VALUE applied"
    if fn=="IFERROR": return excel_iferror(df,kwargs.get("columns"),kwargs.get("replacement",pd.NA)),"IFERROR applied"
    raise ValueError(f"Unsupported Excel function: {function_name}")

def read_uploaded_workbook(raw: bytes, filename: str) -> dict[str,pd.DataFrame]:
    """Read common industrial spreadsheet formats without corrupting text identifiers.

    Delimited files use object/string-compatible parsing so values such as SKU
    "00123" and postal codes with leading zeroes are not silently converted to
    integers before cleaning. XLS/XLSX/XLSM workbooks are parsed once per file.
    """
    if not raw:
        raise ValueError("The uploaded file is empty.")

    name = str(filename or "").strip()
    lower = name.lower()
    ext = lower.rsplit(".", 1)[-1] if "." in lower else ""
    if ext in {"csv", "tsv", "txt"}:
        try:
            text = None
            last_error = None
            for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                try:
                    text = raw.decode(encoding)
                    break
                except UnicodeDecodeError as exc:
                    last_error = exc
            if text is None:
                raise ValueError("The delimited file encoding could not be decoded.") from last_error

            sample = "\n".join(text.splitlines()[:40])
            if ext == "tsv":
                delimiter = "\t"
            else:
                try:
                    delimiter = csv.Sniffer().sniff(sample[:8192], delimiters=",;\t|").delimiter
                except csv.Error:
                    delimiter = "\t" if ext == "txt" and "\t" in sample else ","
            frame = pd.read_csv(io.StringIO(text), sep=delimiter, dtype=object)
            if len(frame.columns) == 0:
                raise ValueError("The delimited file contains no columns.")
            return {"CSV" if ext == "csv" else ("TSV" if ext == "tsv" else "TXT"): frame}
        except (pd.errors.EmptyDataError, UnicodeError) as exc:
            raise ValueError("The delimited file contains no readable table.") from exc
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(
                f"This file could not be read as a table (.{ext}). Check that every row has the same number of columns, or save it "
                "again from Excel as .xlsx or CSV UTF-8 and import that copy."
            ) from exc

    if ext in {"xlsx", "xlsm", "xls"}:
        try:
            # Let pandas select openpyxl for OOXML and xlrd for legacy .xls.
            book = pd.ExcelFile(io.BytesIO(raw))
            return {
                str(sheet): pd.read_excel(book, sheet_name=sheet, dtype=object)
                for sheet in book.sheet_names
            }
        except ImportError as exc:
            if ext == "xls":
                raise ValueError("Legacy .xls support requires xlrd. Save the workbook as .xlsx and retry.") from exc
            raise ValueError(f"Spreadsheet reader dependency is unavailable: {exc}") from exc
        except Exception as exc:
            raise ValueError(
                f"This file could not be opened as an Excel workbook (.{ext}). It may be damaged, protected by a password, or another "
                f"kind of file with a changed ending. Open it in Excel, save a copy as .xlsx and import that copy."
            ) from exc

    raise ValueError("Supported imports are .xlsx, .xlsm, .xls, .csv, .tsv and .txt.")

def _excel_safe_name(raw_name: Any, used: set[str], fallback: str) -> str:
    """Create a legal, unique Excel worksheet name without ever raising."""
    invalid_chars = '[]:*?/\\'
    name = "".join(ch for ch in str(raw_name or "") if ch not in invalid_chars).strip()[:31] or fallback
    base = name
    n = 2
    while name in used:
        suffix = f" ({n})"
        name = (base[:31-len(suffix)] + suffix)[:31]
        n += 1
    used.add(name)
    return name

def _excel_safe_df(value: Any) -> pd.DataFrame:
    """Normalize arbitrary module output into an exportable DataFrame."""
    if isinstance(value, pd.DataFrame):
        out = value.copy(deep=True)
    elif isinstance(value, dict):
        try: out = pd.DataFrame([value])
        except Exception: out = pd.DataFrame({"Value": [str(value)]})
    elif isinstance(value, (list, tuple)):
        try: out = pd.DataFrame(value)
        except Exception: out = pd.DataFrame({"Value": [str(value)]})
    else:
        out = pd.DataFrame({"Value": [] if value is None else [str(value)]})
    # Excel cannot reliably serialize arbitrary Python objects. Convert only
    # problematic object cells to readable strings while preserving numbers/dates.
    for col in out.columns:
        if out[col].dtype == "object":
            out[col] = out[col].map(lambda v: v if v is None or isinstance(v, (str, int, float, bool, pd.Timestamp)) else str(v))
    return out

def _excel_column_width(series: pd.Series, header: Any) -> int:
    """Calculate a bounded width without vectorized len() failures on mixed objects."""
    width = len(str(header)) + 2
    if len(series):
        for value in series.head(500):
            try:
                width = max(width, len(str(value)) + 2)
            except Exception:
                width = max(width, 10)
    return min(55, max(10, width))

def build_excel_report(title: str, tables: Iterable[Tuple[str,pd.DataFrame]], figures=None, audit=None, function_reference=True) -> bytes:
    figures=figures or []; audit=audit or []
    buf=io.BytesIO()
    with excel_writer(buf) as writer:
        workbook=writer.book
        title_fmt=workbook.add_format({"bold":True,"font_size":18,"font_color":"1E3A8A"})
        subtitle_fmt=workbook.add_format({"italic":True,"font_color":"64748B"})
        header_fmt=workbook.add_format({"bold":True,"bg_color":"1E3A8A","font_color":"white","border":1})
        used_names=set()
        for i,(raw_name,df) in enumerate(tables):
            safe_name=_excel_safe_name(raw_name,used_names,f"Table{i+1}")
            safe=_excel_safe_df(df)
            safe.to_excel(writer,index=False,sheet_name=safe_name,startrow=3)
            ws=writer.sheets[safe_name]
            ws.write(0,0,str(title),title_fmt)
            ws.write(1,0,f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",subtitle_fmt)
            for j,col in enumerate(safe.columns): ws.write(3,j,str(col),header_fmt)
            ws.freeze_panes(4,0)
            if len(safe.columns) and len(safe):
                ws.autofilter(3,0,3+len(safe),len(safe.columns)-1)
            numeric_cols=[i for i,col in enumerate(safe.columns) if pd.api.types.is_numeric_dtype(safe[col])]
            if numeric_cols and len(safe) > 0 and len(safe.columns) >= 2:
                chart=workbook.add_chart({"type":"column"})
                for col_idx in numeric_cols:
                    chart.add_series({"name":[safe_name,3,col_idx],"categories":[safe_name,4,0,3+len(safe),0],"values":[safe_name,4,col_idx,3+len(safe),col_idx]})
                chart.set_title({"name":chart_text(f"{safe_name} — Numeric Metrics")})
                chart.set_x_axis({"name":chart_text(safe.columns[0])})
                chart.set_y_axis({"name":"Value"})
                chart.set_legend({"position":"bottom"})
                ws.insert_chart(3,len(safe.columns)+2,chart,{"x_scale":1.25,"y_scale":1.1})
            for j,col in enumerate(safe.columns):
                ws.set_column(j,j,_excel_column_width(safe[col],col))
        if audit:
            audit_df=_excel_safe_df(audit)
            audit_df.to_excel(writer,index=False,sheet_name=_excel_safe_name("Cleaning Audit",used_names,"Audit"))
        if function_reference:
            ref=_excel_safe_df([{"Function":n,"Purpose":d} for n,d in EXCEL_FUNCTIONS])
            ref_name=_excel_safe_name("Excel Functions",used_names,"Functions")
            ref.to_excel(writer,index=False,sheet_name=ref_name)
            writer.sheets[ref_name].freeze_panes(1,0)
    return buf.getvalue()

def build_workbook_bundle(title: str, tables: Iterable[Tuple[str,pd.DataFrame]], figures=None, audit=None) -> bytes:
    xlsx=build_excel_report(title,tables,figures,audit)
    bundle=io.BytesIO()
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("shoir_ie_formatted_workbook.xlsx",xlsx)
        if figures:
            for idx,(label,fig) in enumerate(figures,1):
                safe_label=re.sub(r'[^A-Za-z0-9]+','_',str(label)).lower()
                try:
                    z.writestr(f"charts/chart_{idx}_{safe_label}.html",chart_html(fig))
                except Exception:
                    pass
                try:
                    z.writestr(f"charts/chart_{idx}_{safe_label}.png",chart_png(fig,width=1600,height=900,scale=2))
                except Exception:
                    pass
        readme=(
            f"Shoir-IE Report: {title}\n"
            "The XLSX contains formatted tables and cleaning audit information. "
            "The charts folder contains the exact interactive Plotly figures captured from the module when available.\n"
        )
        z.writestr("README.txt",readme)
    return bundle.getvalue()

def copilot_module_recommendation(prompt: str) -> str:
    """Name the module that fits the request and the plan it needs, or say that none matches."""
    module = recommend(prompt)
    note = method_note(prompt)
    if module is None:
        return " ".join(filter(None, (
            "No module matches this request.", note,
            "Name the calculation or problem, for example OEE, line balancing or late suppliers.",
        )))
    # app.py reads the plan from the text after "Required tier:", so the plan comes last and has no markup.
    return " ".join(filter(None, (f"Recommended module: **{module}**.", note, f"Required tier: {MODULE_REQUIREMENTS[module]}.")))

