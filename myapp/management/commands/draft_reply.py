"""
A6：在終端機請 Agent 替一張工單草擬回覆（和工單頁的「Agent 草擬回覆」按鈕做一樣的事）。

    python manage.py draft_reply 41

沒有開網頁、沒有登入帳號時，可以用這個指令練習。草稿一樣會存成一筆 AgentDraftRecord，
之後打開那張工單的人工審核頁面就看得到。
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from myapp.agent_assist import run_agent_draft
from myapp.models import SupportTicket
from myapp.usage import usage


class Command(BaseCommand):

    help = "請客服 Agent 替一張工單草擬回覆（只用只讀工具）"

    def add_arguments(self, parser):
        parser.add_argument("ticket_id", type=int, help="工單編號")

    def handle(self, *args, **options):
        ticket = SupportTicket.objects.filter(pk=options["ticket_id"]).select_related("order").first()
        if ticket is None:
            raise CommandError(f"查不到工單 {options['ticket_id']}")

        user = get_user_model().objects.filter(is_superuser=True).first() or get_user_model().objects.first()
        if user is None:
            raise CommandError("資料庫裡還沒有任何帳號，請先執行 python manage.py createsuperuser")

        usage.reset()
        record, error = run_agent_draft(ticket, user)
        if error is not None:
            raise CommandError(f"沒有完成：{error}")

        self.stdout.write(f"\n工單 {ticket.pk} 交給 Agent 的問題：{record.question}\n")
        for number, step in enumerate(record.steps, start=1):
            self.stdout.write(self.style.HTTP_INFO(f"第 {number} 步：{step['action']} {step['action_input']}"))
            self.stdout.write(f"  想法：{step['thought']}")
            if step["observation"]:
                self.stdout.write(f"  查到：{step['observation']}")
        self.stdout.write("")
        self.stdout.write(usage.summary())
        if record.handed_to_human:
            self.stdout.write(self.style.WARNING(f"【沒有草稿，建議人工直接處理】{record.reason}"))
        self.stdout.write(f"草稿：{record.answer}")
        self.stdout.write(self.style.SUCCESS(f"已存成草稿紀錄 #{record.pk}（工單頁面也看得到）"))
