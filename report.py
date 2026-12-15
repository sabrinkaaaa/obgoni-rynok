import html

import pandas as pd

STYLE = """
body { font-family: Arial, sans-serif; max-width: 1100px; margin: 30px auto; color: #222; }
h1 { font-size: 26px; }
h2 { font-size: 20px; margin-top: 32px; border-bottom: 1px solid #ddd; padding-bottom: 4px; }
table { border-collapse: collapse; margin: 10px 0; font-size: 14px; }
th, td { border: 1px solid #ccc; padding: 4px 8px; text-align: left; }
th { background: #f2f2f2; }
p { margin: 6px 0; }
.note { color: #666; font-size: 13px; }
"""


def make_report(title, sections):
    # В разделе могут быть строки текста, таблицы pandas и графики Plotly.
    parts = [f"<h1>{html.escape(title)}</h1>"]
    plotly_added = False
    for heading, items in sections:
        parts.append(f"<h2>{html.escape(heading)}</h2>")
        for item in items:
            if isinstance(item, str):
                parts.append(f"<p>{html.escape(item)}</p>")
            elif isinstance(item, pd.DataFrame):
                parts.append(item.to_html(index=False, border=0))
            else:
                # Библиотеку графиков встраиваем один раз (около 4,5 МБ),
                # чтобы отчёт открывался и без интернета.
                parts.append(item.to_html(full_html=False, include_plotlyjs=not plotly_added,
                                          default_height=500,
                                          # Кнопки над графиком подписаны по-английски.
                                          config={"displayModeBar": False}))
                plotly_added = True
    body = "\n".join(parts)
    return (f"<!DOCTYPE html>\n<html lang=\"ru\">\n<head>\n<meta charset=\"utf-8\">\n"
            f"<title>{html.escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n"
            f"<body>\n{body}\n</body>\n</html>\n")
