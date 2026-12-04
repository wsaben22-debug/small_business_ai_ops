"""
用評估集替「找資料」打分數。

執行方式：
    python manage.py evaluate_retrieval                     # 關鍵字搜尋（不用 API）
    python manage.py evaluate_retrieval --method semantic   # 語意搜尋（要 GEMINI_API_KEY）
    python manage.py evaluate_retrieval --method hybrid     # 混合搜尋（要 GEMINI_API_KEY）
    python manage.py evaluate_retrieval --method rerank     # 混合 + Gemini 重新排序（要 GEMINI_API_KEY）
    python manage.py evaluate_retrieval --method compare    # 四種一起比，印成一張表
    python manage.py evaluate_retrieval --top-k 5
"""

from django.core.management.base import BaseCommand

from myapp.embedding_service import GeminiEmbedder
from myapp.knowledge_service import load_knowledge_chunks
from myapp.retrieval_evaluation import (
    evaluate,
    hit_rate,
    load_questions,
    mean_reciprocal_rank,
)
from myapp.rerank_service import GeminiReranker, RerankSearch
from myapp.retrieval_service import HybridSearch, KeywordIndex, SemanticIndex


METHOD_NAMES = {"keyword": "關鍵字", "semantic": "語意", "hybrid": "混合", "rerank": "混合+重排"}
ALL_METHODS = ["keyword", "semantic", "hybrid", "rerank"]


class Command(BaseCommand):

    help = "用評估集計算搜尋的命中率與 MRR"

    def add_arguments(self, parser):
        parser.add_argument("--top-k", type=int, default=3, help="前幾名算命中")
        parser.add_argument(
            "--method",
            choices=ALL_METHODS + ["compare"],
            default="keyword",
            help="要評估哪一種搜尋",
        )

    def build_searches(self, methods):
        """只建立需要的索引：只跑關鍵字時，完全不碰 Gemini。"""

        chunks = load_knowledge_chunks()
        keyword = KeywordIndex(chunks)
        searches = {"keyword": keyword.search}

        if set(methods) & {"semantic", "hybrid", "rerank"}:
            semantic = SemanticIndex(chunks, GeminiEmbedder())
            searches["semantic"] = semantic.search
            searches["hybrid"] = HybridSearch(keyword, semantic).search
            # 初選用混合搜尋拿 10 塊，複選交給 Gemini 重新排序
            self.rerank_search = RerankSearch(searches["hybrid"], GeminiReranker())
            searches["rerank"] = self.rerank_search.search

        return {m: searches[m] for m in methods}

    def handle(self, *args, **options):
        top_k = options["top_k"]
        method = options["method"]
        methods = ALL_METHODS if method == "compare" else [method]

        questions = load_questions()
        searches = self.build_searches(methods)
        all_results = {m: evaluate(searches[m], questions) for m in methods}

        if method == "compare":
            self.print_comparison(all_results, top_k)
        else:
            self.print_details(all_results[method], top_k, METHOD_NAMES[method])

        # 重新排序有失敗、改用混合結果的題目，一定要說出來，不然分數會誤導人
        failed = getattr(self, "rerank_search", None)
        if "rerank" in methods and failed and failed.fallback_queries:
            self.stdout.write(self.style.WARNING(
                f"\n注意：有 {len(failed.fallback_queries)} 題重新排序失敗，"
                "那幾題改用混合搜尋的結果，所以「混合+重排」的分數不準。晚點再跑一次即可（成功的題目已存快取）："
            ))
            for query in failed.fallback_queries:
                self.stdout.write(f"  {query}")

    def print_details(self, results, top_k, name):
        # 每一題：✓ 命中、✗ 沒命中，並印出正確那塊排第幾名
        for r in results:
            mark = "✓" if r.hit(top_k) else "✗"
            rank_text = f"第 {r.rank} 名" if r.rank else "沒找到"
            self.stdout.write(f"{mark} [{r.question_id}][{r.style}] {r.question}　→ {rank_text}")

            if not r.hit(top_k):
                top = "、".join(r.found_ids[:top_k]) or "（一塊都沒找到）"
                self.stdout.write(f"     應該是 {'、'.join(r.expected)}，實際前 {top_k} 名：{top}")

        # 依問法分組，看哪一種問法最弱
        self.stdout.write("")
        for style in sorted({r.style for r in results}):
            group = [r for r in results if r.style == style]
            hits = sum(r.hit(top_k) for r in group)
            self.stdout.write(f"{style}：{hits}/{len(group)} 題命中")

        self.stdout.write(self.style.SUCCESS(
            f"【{name}】Hit Rate@{top_k} = {hit_rate(results, top_k):.1%}　"
            f"MRR = {mean_reciprocal_rank(results):.3f}　（共 {len(results)} 題）"
        ))

    def print_comparison(self, all_results, top_k):
        styles = sorted({r.style for r in next(iter(all_results.values()))})

        header = f"{'方法':<6}Hit@{top_k}   MRR    " + "  ".join(styles)
        self.stdout.write(header)
        for method, results in all_results.items():
            by_style = []
            for style in styles:
                group = [r for r in results if r.style == style]
                by_style.append(f"{sum(r.hit(top_k) for r in group)}/{len(group)}")
            self.stdout.write(
                f"{METHOD_NAMES[method]:<6}{hit_rate(results, top_k):6.1%}  "
                f"{mean_reciprocal_rank(results):.3f}  " + "  ".join(by_style)
            )

        # 列出「各方法結果不一樣」的題目，最值得看
        self.stdout.write("\n各方法表現不同的題目：")
        ids = [r.question_id for r in next(iter(all_results.values()))]
        for index, question_id in enumerate(ids):
            marks = {m: all_results[m][index].hit(top_k) for m in all_results}
            if len(set(marks.values())) > 1:
                question = all_results["keyword"][index].question
                detail = "　".join(
                    f"{METHOD_NAMES[m]}{'✓' if ok else '✗'}" for m, ok in marks.items()
                )
                self.stdout.write(f"  [{question_id}] {question}　{detail}")
