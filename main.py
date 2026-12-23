import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from report_html import save_html_report

# ==============================================================================
# ТЕСТОВЫЕ ДОПУЩЕНИЯ (ПОРОГИ ДЛЯ ВЫЯВЛЕНИЯ ПРОБЛЕМНЫХ АРТИКУЛОВ)
# Вынесены в константы в начало файла, чтобы при изменении бизнес-правил
# компании их можно было скорректировать в одном месте без правки логики.
# ==============================================================================
DRR_THRESHOLD_PERCENT = 15.0           # Доля рекламных расходов > 15% от выручки
ORDERS_DROP_THRESHOLD_PERCENT = -25.0  # Снижение заказов <= -25% относительно вчерашнего дня
STOCK_DAYS_THRESHOLD = 3.0             # Запас остатков менее чем на 3 дня при текущем темпе продаж


@dataclass
class SkuReport:
    """Модель данных одного артикула: исходные показатели, расчётные метрики и выводы."""

    sku: str
    orders_yesterday: int
    orders_today: int
    stock: int
    revenue: float
    ad_spend: float
    orders_dynamic_pct: float
    drr_pct: float
    days_of_stock: float | None
    issues: list[str]
    recommendations: list[str]

    @property
    def is_problematic(self) -> bool:
        """Флаг проблемного SKU: True, если выявлена хотя бы одна проблема."""
        return len(self.issues) > 0


def parse_number(value: str) -> float:
    """
    Очищает строковое число из CSV перед преобразованием во float.
    Убирает обычные и неразрывные пробелы (\xa0, часто встречающиеся в выгрузках Excel/Google Sheets),
    а также заменяет десятичную запятую на точку.
    """
    cleaned = value.replace(" ", "").replace("\xa0", "").replace(",", ".").strip()
    return float(cleaned)


def analyze_row(row: dict[str, str]) -> SkuReport:
    """
    Выполняет расчёт метрик по одному артикулу, проверяет пороговые условия
    и формирует список проблем и рекомендаций для менеджера.
    """
    sku = row["Артикул"].strip()
    orders_yesterday = int(parse_number(row["Заказы вчера"]))
    orders_today = int(parse_number(row["Заказы сегодня"]))
    stock = int(parse_number(row["Остаток шт."]))
    revenue = parse_number(row["Выручка руб."])
    ad_spend = parse_number(row["Реклама руб."])

    # 1. Динамика заказов: (Заказы сегодня - Заказы вчера) / Заказы вчера * 100%
    # Добавлена защита от деления на ноль на случай, если вчера заказов не было.
    if orders_yesterday > 0:
        orders_dynamic_pct = ((orders_today - orders_yesterday) / orders_yesterday) * 100
    else:
        orders_dynamic_pct = 100.0 if orders_today > 0 else 0.0

    # 2. Доля рекламных расходов (ДРР): Расходы на рекламу / Выручка * 100%
    # Если выручка нулевая, но реклама тратилась — фиксируем 100% (неэффективный расход).
    drr_pct = (ad_spend / revenue * 100) if revenue > 0 else (100.0 if ad_spend > 0 else 0.0)

    # 3. Оборачиваемость остатка в днях при темпе продаж сегодняшнего дня.
    # Позволяет оценить риск обнуления карточки (Out-of-Stock) с учётом скорости заказов.
    days_of_stock = (stock / orders_today) if orders_today > 0 else None

    issues: list[str] = []
    recommendations: list[str] = []

    # Используем независимые проверки (if, а не elif), так как у одного артикула
    # может быть несколько проблем одновременно (например, высокий ДРР + падение заказов).

    # Проверка 1: Превышение порога ДРР
    if drr_pct > DRR_THRESHOLD_PERCENT:
        issues.append(f"Высокий ДРР: {drr_pct:.1f}% (порог > {DRR_THRESHOLD_PERCENT:.0f}%)")
        recommendations.append(
            "Оптимизировать рекламную кампанию: снизить ставки в авторекламе/поиске, "
            "почистить нерелевантные поисковые кластеры и перераспределить бюджет на конверсионные ключи."
        )

    # Проверка 2: Резкое падение заказов за сутки
    if orders_dynamic_pct <= ORDERS_DROP_THRESHOLD_PERCENT:
        issues.append(
            f"Резкое падение заказов: {orders_dynamic_pct:+.1f}% (порог <= {ORDERS_DROP_THRESHOLD_PERCENT:.0f}%)"
        )
        recommendations.append(
            "Провести аудит карточки товара: проверить изменение цены/СПП относительно конкурентов, "
            "позиции в выдаче, наличие негативных отзывов за последние сутки и корректность работы рекламы."
        )

    # Проверка 3: Нулевой или критически низкий остаток (риск Out-of-Stock)
    if stock == 0:
        issues.append("Нулевой остаток (Out-of-Stock)")
        recommendations.append("Срочно отгрузить партию на склад и временно приостановить рекламу до поступления товара.")
    elif days_of_stock is not None and days_of_stock < STOCK_DAYS_THRESHOLD:
        issues.append(
            f"Критически низкий остаток: {stock} шт. (хватит на ~{days_of_stock:.1f} дн., порог < {STOCK_DAYS_THRESHOLD:.0f} дн.)"
        )
        recommendations.append(
            "Срочно сформировать поставку на склад FBO/FBS. При невозможности быстрой отгрузки — "
            "плавно скорректировать цену или снизить рекламную активность, чтобы избежать обнуления карточки."
        )

    return SkuReport(
        sku=sku,
        orders_yesterday=orders_yesterday,
        orders_today=orders_today,
        stock=stock,
        revenue=revenue,
        ad_spend=ad_spend,
        orders_dynamic_pct=orders_dynamic_pct,
        drr_pct=drr_pct,
        days_of_stock=days_of_stock,
        issues=issues,
        recommendations=recommendations,
    )


def process_file(input_path: Path, output_path: Path) -> None:
    """
    Читает входной CSV-файл, прогоняет каждую строку через анализатор,
    сохраняет отчёты в Markdown и HTML и выводит сводку с причинами в консоль.
    """
    if not input_path.exists():
        raise FileNotFoundError(f"Файл с данными не найден: {input_path}")

    # Кодировка utf-8-sig корректно обрабатывает файлы, сохранённые в Excel с BOM-меткой
    with input_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        reports = [analyze_row(row) for row in reader if row.get("Артикул")]

    problematic = [r for r in reports if r.is_problematic]
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Сборка итогового отчёта в формате Markdown (удобно читать в любом редакторе и на GitHub)
    lines = [
        "# Ежедневный отчёт по артикулам маркетплейса",
        "",
        f"- **Дата формирования:** {generated_at}",
        f"- **Источник данных:** `{input_path.name}`",
        f"- **Всего проверено SKU:** {len(reports)} | **Проблемных SKU:** {len(problematic)}",
        "",
        "## Тестовые допущения (пороги оценки)",
        f"- **Высокий ДРР:** `> {DRR_THRESHOLD_PERCENT:.0f}%` от выручки.",
        f"- **Критическое падение заказов:** `<= {ORDERS_DROP_THRESHOLD_PERCENT:.0f}%` относительно вчерашнего дня.",
        f"- **Риск дефицита (Out-of-Stock):** запас товара менее чем на `{STOCK_DAYS_THRESHOLD:.0f}` дня при текущем темпе заказов.",
        "",
        "## 1. Сводная таблица показателей",
        "",
        "| Артикул | Заказы (вчера → сегодня) | Динамика заказов | Остаток, шт. | Запас, дн. | Выручка, ₽ | Реклама, ₽ | ДРР | Статус |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]

    for r in reports:
        days_str = f"{r.days_of_stock:.1f}" if r.days_of_stock is not None else "—"
        status_str = "⚠️ Требует внимания" if r.is_problematic else "✅ Норма"
        lines.append(
            f"| **{r.sku}** | {r.orders_yesterday} → {r.orders_today} | {r.orders_dynamic_pct:+.1f}% | "
            f"{r.stock} | {days_str} | {r.revenue:,.0f} ₽ | {r.ad_spend:,.0f} ₽ | {r.drr_pct:.1f}% | {status_str} |"
        )

    lines.extend(["", "## 2. Проблемные артикулы и рекомендации менеджеру", ""])

    if not problematic:
        lines.append("Проблемных артикулов по заданным критериям не выявлено.")
    else:
        for r in problematic:
            lines.append(f"### Артикул {r.sku}")
            lines.append("**Выявленные проблемы:**")
            for issue in r.issues:
                lines.append(f"- {issue}")
            lines.append("")
            lines.append("**Рекомендации:**")
            for rec in r.recommendations:
                lines.append(f"- {rec}")
            lines.append("")

    # Сохраняем Markdown-отчёт
    output_path.write_text("\n".join(lines), encoding="utf-8")

    # Сохраняем красивый визуальный HTML-отчёт через отдельный модуль report_html.py
    html_path = output_path.with_suffix(".html")
    save_html_report(
        reports=reports,
        input_name=input_path.name,
        generated_at=generated_at,
        html_path=html_path,
        drr_threshold=DRR_THRESHOLD_PERCENT,
        drop_threshold=ORDERS_DROP_THRESHOLD_PERCENT,
        stock_days_threshold=STOCK_DAYS_THRESHOLD,
    )

    # Вывод оперативной сводки в консоль с указанием причин по проблемным SKU
    print(f"\n=== ОТЧЁТЫ СФОРМИРОВАНЫ ({input_path.name} -> {output_path.name}, {html_path.name}) ===")
    for r in reports:
        flag = "[ПРОБЛЕМА]" if r.is_problematic else "[ОК]      "
        days_info = f" (~{r.days_of_stock:.1f} дн.)" if r.days_of_stock is not None else ""
        reasons = f" -> Причина: {'; '.join(r.issues)}" if r.is_problematic else ""
        print(
            f"{flag} {r.sku}: заказы {r.orders_yesterday}->{r.orders_today} ({r.orders_dynamic_pct:+.1f}%), "
            f"ДРР={r.drr_pct:.1f}%, остаток={r.stock} шт.{days_info}{reasons}"
        )
    print(f"\nНайдено проблемных артикулов: {len(problematic)} из {len(reports)}.")
    print(f"Подробные отчёты сохранены в файлы: {output_path} и {html_path}\n")


if __name__ == "__main__":
    # Настройка CLI-аргументов для повторного запуска на новых файлах без изменения кода
    parser = argparse.ArgumentParser(description="Анализ показателей SKU маркетплейса и формирование отчёта.")
    parser.add_argument(
        "-i", "--input",
        type=Path,
        default=Path("data.csv"),
        help="Путь к входному CSV-файлу с данными (по умолчанию: data.csv)",
    )
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("report.md"),
        help="Путь для сохранения итогового отчёта (по умолчанию: report.md)",
    )
    args = parser.parse_args()
    process_file(args.input, args.output)