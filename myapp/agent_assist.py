"""
Agent 第六步：把 Agent 接回專案本體，當「客服人員的助理」（PDF A6）。

A1～A5 的 Agent 只能在終端機用 ask_agent 跑，專案裡沒有任何頁面會用到它。
可是專案本來就有「顧客的話」：工單內容。也本來就有使用者：在人工審核頁面看工單的客服人員。

所以 A6 做的事：
    客服人員在工單頁按「Agent 草擬回覆」
    → Agent 讀這張工單（顧客原話＋訂單編號）
    → 用只讀工具查政策、查訂單（不能提出退款申請）
    → 寫出回覆草稿，連同每一步做了什麼，存成一筆 AgentDraftRecord
    → 客服人員看完，自己決定要不要用、要不要改；要不要退款，照原本的人工審核表單決定

業界叫這種做法 Agent Assist（客服助理、副駕駛 Copilot）：
    AI 不直接對顧客說話，一定有人看過才送出。比直接面對顧客的 Agent 容易上線很多。
"""

import logging

from .agent_service import FINAL_ANSWER
from .models import AgentDraftRecord
from .usage import usage


ELIGIBLE_STATUSES = ("open", "in_progress")

logger = logging.getLogger(__name__)


def build_assist_question(ticket):
    """
    把一張工單變成給 Agent 的問題。

    放進：訂單 DEMO-O003 的工單，顧客寫「耳機壞了，我要退款」
    得到：「訂單編號：DEMO-O003。顧客訊息：耳機壞了，我要退款」
    顧客訊息裡如果有提示注入，Agent 一開始的檢查一樣會抓到（A5）。
    """

    parts = []
    if ticket.order_id:
        parts.append(f"訂單編號：{ticket.order.order_number}。")
    parts.append(f"顧客訊息：{ticket.message}")
    return "".join(parts)


def run_agent_draft(ticket, user, agent=None):
    """
    請 Agent 替這張工單草擬回覆，存一筆紀錄。回傳 (紀錄, 錯誤代碼)。

    agent：測試時換成假的；平常用 build_agent(assist=True)，只有只讀工具。
    """

    if ticket.status not in ELIGIBLE_STATUSES:
        return None, "AGENT_DRAFT_TICKET_NOT_ELIGIBLE"

    before = usage.total_calls
    try:
        if agent is None:
            from .agent_service import build_agent

            agent = build_agent(assist=True)
        result = agent.handle(build_assist_question(ticket))
    except Exception:
        # 例如沒有設定 GEMINI_API_KEY、知識庫讀不到。頁面不能因此壞掉，人工審核要能繼續（往安全的方向倒，A5）
        logger.exception("Agent 草擬回覆失敗（工單 %s）", ticket.pk)
        return None, "AGENT_DRAFT_FAILED"

    record = AgentDraftRecord.objects.create(
        ticket=ticket,
        requested_by=user,
        question=result.question,
        answer=result.answer,
        handed_to_human=result.handed_to_human,
        reason=result.reason[:200],
        steps=[
            {
                "thought": s.thought,
                "action": "給出回答" if s.action == FINAL_ANSWER else s.action,
                "action_input": "" if s.action == FINAL_ANSWER else s.action_input,
                "observation": s.observation,
            }
            for s in result.steps
        ],
        gemini_calls=usage.total_calls - before,
    )
    return record, None
