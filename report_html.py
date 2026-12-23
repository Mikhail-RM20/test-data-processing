import html
from pathlib import Path

def save_html_report(
    reports: list,
    input_name: str,
    generated_at: str,
    html_path: Path,
    drr_threshold: float,
    drop_threshold: float,
    stock_days_threshold: float,
) -> None:
    """Формирует и сохраняет красивый самодостаточный HTML-отчёт с таблицей и рекомендациями."""
    problematic = [r for r in reports if r.is_problematic]

    rows_html = []
    for r in reports:
        days_str = f"{r.days_of_stock:.1f} дн." if r.days_of_stock is not None else "—"
        badge = (
            '<span class="badge warn">⚠️ Требует внимания</span>'
            if r.is_problematic
            else '<span class="badge ok">✅ Норма</span>'
        )
        dyn_class = "neg" if r.orders_dynamic_pct <= drop_threshold else ("pos" if r.orders_dynamic_pct > 0 else "")
        drr_class = "neg" if r.drr_pct > drr_threshold else ""

        rows_html.append(f"""
        <tr>
            <td><strong>{html.escape(r.sku)}</strong></td>
            <td>{r.orders_yesterday} → {r.orders_today}</td>
            <td class="{dyn_class}"><strong>{r.orders_dynamic_pct:+.1f}%</strong></td>
            <td>{r.stock} шт.</td>
            <td>{days_str}</td>
            <td>{r.revenue:,.0f} ₽</td>
            <td>{r.ad_spend:,.0f} ₽</td>
            <td class="{drr_class}"><strong>{r.drr_pct:.1f}%</strong></td>
            <td>{badge}</td>
        </tr>
        """)

    cards_html = []
    if not problematic:
        cards_html.append("<p>Проблемных артикулов по заданным критериям не выявлено.</p>")
    else:
        for r in problematic:
            issues_li = "".join(f"<li>{html.escape(i)}</li>" for i in r.issues)
            recs_li = "".join(f"<li>{html.escape(rec)}</li>" for rec in r.recommendations)
            cards_html.append(f"""
            <div class="card">
                <h3>Артикул {html.escape(r.sku)}</h3>
                <div class="block-title">Выявленные проблемы:</div>
                <ul>{issues_li}</ul>
                <div class="block-title">Рекомендации менеджеру:</div>
                <ul>{recs_li}</ul>
            </div>
            """)

    page = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Отчёт по артикулам маркетплейса</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f8fafc; color: #1e293b; margin: 0; padding: 32px; }}
        .container {{ max-width: 1050px; margin: 0 auto; background: #fff; padding: 32px; border-radius: 12px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); }}
        h1 {{ margin-top: 0; font-size: 24px; color: #0f172a; }}
        h2 {{ font-size: 18px; margin-top: 28px; border-bottom: 1px solid #e2e8f0; padding-bottom: 8px; }}
        .meta {{ display: flex; flex-wrap: wrap; gap: 16px; background: #f1f5f9; padding: 12px 16px; border-radius: 8px; font-size: 14px; margin-bottom: 16px; }}
        .assumptions {{ background: #fffbeb; border: 1px solid #fde68a; padding: 12px 16px; border-radius: 8px; font-size: 13px; color: #92400e; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }}
        th, td {{ padding: 10px 12px; border-bottom: 1px solid #e2e8f0; text-align: center; }}
        th {{ background: #f8fafc; font-weight: 600; color: #475569; }}
        td:first-child, th:first-child {{ text-align: left; }}
        .badge {{ padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }}
        .badge.warn {{ background: #fef2f2; color: #b91c1c; }}
        .badge.ok {{ background: #ecfdf5; color: #047857; }}
        .neg {{ color: #dc2626; }}
        .pos {{ color: #059669; }}
        .card {{ border: 1px solid #e2e8f0; border-left: 4px solid #ef4444; border-radius: 8px; padding: 16px 20px; margin-bottom: 16px; background: #fff; }}
        .card h3 {{ margin: 0 0 10px 0; font-size: 16px; color: #0f172a; }}
        .block-title {{ font-weight: 600; font-size: 13px; color: #475569; margin-top: 8px; }}
        ul {{ margin: 6px 0 8px 20px; padding: 0; font-size: 14px; line-height: 1.5; }}
        @media print {{ body {{ background: #fff; padding: 0; }} .container {{ box-shadow: none; }} }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Ежедневный отчёт по артикулам маркетплейса</h1>
        <div class="meta">
            <span><strong>Дата:</strong> {generated_at}</span>
            <span><strong>Источник:</strong> {html.escape(input_name)}</span>
            <span><strong>Проверено SKU:</strong> {len(reports)}</span>
            <span><strong>Проблемных:</strong> {len(problematic)}</span>
        </div>
        <div class="assumptions">
            <strong>Тестовые допущения (пороги):</strong>
            Высокий ДРР &gt; {drr_threshold:.0f}% &nbsp;|&nbsp;
            Падение заказов &le; {drop_threshold:.0f}% &nbsp;|&nbsp;
            Дефицит остатков &lt; {stock_days_threshold:.0f} дн.
        </div>

        <h2>1. Сводная таблица показателей</h2>
        <table>
            <thead>
                <tr>
                    <th>Артикул</th>
                    <th>Заказы</th>
                    <th>Динамика</th>
                    <th>Остаток</th>
                    <th>Запас</th>
                    <th>Выручка</th>
                    <th>Реклама</th>
                    <th>ДРР</th>
                    <th>Статус</th>
                </tr>
            </thead>
            <tbody>
                {"".join(rows_html)}
            </tbody>
        </table>

        <h2>2. Проблемные артикулы и рекомендации менеджеру</h2>
        {"".join(cards_html)}
    </div>
</body>
</html>"""
    html_path.write_text(page, encoding="utf-8")
