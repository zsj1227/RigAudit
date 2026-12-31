from typing import Any, Dict, List, Optional
from backend.llm_client import BYOKLLMClient
from backend.models import ApiConfig


async def compare_reports(reports: List[Dict[str, Any]], api_config: Optional[ApiConfig] = None) -> Dict[str, Any]:
    if not reports:
        return {"winner_id": None, "best_value_id": None, "verdict": "请至少添加 2 套方案进行对比。"}

    winner = max(reports, key=lambda r: (r.get("score", 0), -r.get("price_audit", {}).get("net_premium", 0)))
    best_value = min(reports, key=lambda r: r.get("price_audit", {}).get("raw_diff", 999999))
    cheapest = min(reports, key=lambda r: r.get("price_audit", {}).get("quoted_price", 999999))
    losers = [r for r in reports if r.get("score", 0) < 60 or r.get("fatal_count", 0) > 0]

    parts_verdict = []
    if losers:
        names = "、".join(f"「{r['title']}」({r['score']}分)" for r in losers)
        parts_verdict.append(f"建议直接淘汰 {names}，存在明显供电/电源或严重溢价坑；")

    w_price = winner["price_audit"]["quoted_price"]
    w_diff = winner["price_audit"]["raw_diff"]
    parts_verdict.append(
        f"综合最推荐「{winner['title']}」（{winner['score']}分，整机 ¥{w_price:,}，较散件差价 {w_diff:+,} 元），核心用料更稳妥；"
    )
    if cheapest["id"] != winner["id"] and cheapest.get("score", 0) >= 75:
        save = w_price - cheapest["price_audit"]["quoted_price"]
        if save > 0:
            parts_verdict.append(
                f"若想控制预算，「{cheapest['title']}」（{cheapest['score']}分）可少花 ¥{save:,} 且无致命硬伤，性价比出色。"
            )

    verdict_text = "".join(parts_verdict)

    llm = BYOKLLMClient(api_config)
    if llm.enabled:
        brief = "\n".join(
            f"- {r['title']}：综合{r['score']}分，整机¥{r['price_audit']['quoted_price']}，散件¥{r['price_audit']['diy_total']}，致命问题{r.get('fatal_count',0)}项，结论：{r['verdict']}"
            for r in reports
        )
        ai_verdict = await llm.chat_text(
            "你是极其严苛、客观、绝不和稀泥的装机对比裁决专家。请用 2~3 句直白犀利的中文给出最终选买裁决，直接点出淘汰哪套（说明硬伤或溢价）、首选哪套，以及多花的每一笔钱到底值不值。",
            [{"role": "user", "content": brief}],
            temperature=0.25,
            max_tokens=240,
        )
        if ai_verdict and len(ai_verdict.strip()) > 20:
            verdict_text = ai_verdict.strip()

    return {
        "winner_id": winner["id"],
        "best_value_id": best_value["id"],
        "cheapest_id": cheapest["id"],
        "verdict": verdict_text,
    }
