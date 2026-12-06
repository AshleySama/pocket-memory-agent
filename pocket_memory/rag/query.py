# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class QueryUnderstanding:
    """A bounded, inspectable interpretation of one user question.

    Conversation history is deliberately used only to recover an omitted
    subject.  Assistant answers never become retrieval evidence and a complete
    new question never inherits the previous topic.
    """

    original_query: str
    normalized_query: str
    retrieval_query: str
    evidence_question: str
    contract_question: str
    mode: str
    subject: str
    confidence: float
    reason: str
    entities: tuple[str, ...]
    requested_fields: tuple[str, ...]
    operation: str
    time_expressions: tuple[str, ...]
    aliases: tuple[str, ...]
    prior_user_question: str = ""
    ambiguous_candidates: tuple[str, ...] = ()

    @property
    def history_used(self) -> bool:
        return self.mode == "contextual_followup"

    def conversation_payload(self) -> dict:
        questions = [self.normalized_query]
        if self.history_used and self.prior_user_question:
            questions.insert(0, self.prior_user_question)
        return {
            "mode": self.mode,
            "subject": self.subject or self.normalized_query,
            "questions": questions,
            "confidence": round(self.confidence, 2),
        }

    def diagnostics(self) -> dict:
        """Return content-light diagnostics suitable for local eval reports."""
        return {
            "mode": self.mode,
            "history_used": self.history_used,
            "confidence": round(self.confidence, 3),
            "reason": self.reason,
            "entity_count": len(self.entities),
            "requested_fields": list(self.requested_fields),
            "operation": self.operation,
            "time_expression_count": len(self.time_expressions),
            "alias_count": len(self.aliases),
        }


class QueryResolver:
    """Resolve only explicit or strongly elliptical follow-up questions.

    This is intentionally deterministic and conservative.  It costs no model
    call on a CPU-only laptop and gives regression tests a stable decision
    boundary.  Broader model-based rewriting belongs to the later, gated query
    expansion stage rather than this safety-critical subject resolver.
    """

    _AMBIGUOUS_ACTION = re.compile(
        r"^(?:为什么|为何|怎么)(?:会)?(?:不能|无法|不可以|没法)"
        r"(?:回退|删除|移除|清空|保存|上传|下载|导出|合并|还原|打开)[?？。！!]*$",
        re.IGNORECASE,
    )
    _ANAPHOR_NOUN_CLASSIFIERS = (
        r"(?:个|辆|台|只|间|处|座|条|项|份|笔|套|批|款|种|家|组|班|架|艘|枚|笼|罐|单|名|位|盘|匣|箱|盒|管|片|本|册|张|扇|道|口|栋|层|排|列|号|天|日|场|堂|节|门|趟|次)?"
        r"(?:(?:合作|签约|对接|参展|外派|驻场|目标|相关|借用|临时)?(?:工位|车辆|车|高铁|动车|列车|航班|设备|器材|机器|仪器|探头|项目|方案|对象|样品|样张|卷册|展箱|线路|展厅|讲堂|课程|课|会议|会|科室|班组|教研室|专项组|柜台|冷柜|窗口|泊位|房间|会议室|教室|会谈间|场馆|展馆|美术馆|科技馆|文化馆|供应商|服务商|快印店|机构|门店|店|书店|公司|客户|单位|馆|社|坊|同事|讲师|人员|记录|台账|额度|配额|门|窑|炉|钵|轮))?"
    )
    _DEICTIC_START = re.compile(
        rf"^(?:请问|帮我(?:查下|算下|看看|瞅一眼)\s*)?"
        rf"(?:那(?:么)?|它(?:们|的)?|其|(?:这|那|该|此|上述|前述|另一){_ANAPHOR_NOUN_CLASSIFIERS})(?!次演示)",
        re.IGNORECASE,
    )
    _ELLIPTICAL_START = re.compile(
        r"^(?:超过|低于|高于|少于|多于|不到|达到|正式上线前|上线前|发布前|"
        r"签约前|签约后|审批后|到期前|发生后|完成后|"
        r"回来(?:那趟|那班|坐哪|呢)|回程(?:那趟|那班|坐哪|呢)|返程(?:那趟|那班|坐哪|呢)|回去(?:那趟|那班|坐哪|呢)|"
        r"去程(?:那趟|那班|坐哪|呢)|去的时候(?:坐哪|呢)|当天(?:上午|下午|晚上|几点)|那天(?:上午|下午|晚上|几点))",
        re.IGNORECASE,
    )
    _FIELD_ONLY = re.compile(
        r"^(?:那)?(?:注册信息|资质|金额|阈值|期限|日期|时间|负责人|场景|功能|"
        r"风险|状态|下一步|模型大小|多大|原因|依据|结论|范围|流程|审批|"
        r"适用场景|核心功能)(?:呢|是什么|有哪些|有多少|怎么做|如何处理)?[?？。！!]*$",
        re.IGNORECASE,
    )
    _SUBJECTLESS_DEADLINE_FIELD = re.compile(
        r"^(?:那(?:么)?)?(?:"
        r"最(?:迟|晚|早|后)(?:呢|(?:是|要|得|该|须)?(?:几点|何时|什么时候|多少)(?:交|送|还|到|截止|碰头|签收|办理|交接|呢)?)?|"
        r"(?:要|得|该|须)?几点(?:交|送|还|到|截止|碰头|签收|办理|交接|呢)?|"
        r"(?:交|送|还)?(?:去|到|在)?(?:哪个(?:台|柜|窗|室|间|处|站|库|亭|口|点)|哪里|哪儿|哪)(?:交|送|还|碰头|签收|办理|交接|呢)?|"
        r"(?:截止|交接|送交|报送)(?:时间|时刻|地点|窗口)(?:呢|是?(?:几点|哪里|哪儿|哪个))?"
        r")[?？。！!]*$",
        re.IGNORECASE,
    )
    _SUBJECTLESS_EVENT_FOLLOWUP = re.compile(
        r"^(?:请问|那(?:么)?)?(?:具体)?(?:定在|约在|排在|安排在|改在|是在|在|是)?"
        r"(?:(?:上午|下午|晚上|早上)?几点(?:钟)?(?:开始|开讲|开场|开会|上课|举办|结束|发车|出发|呢)?|"
        r"(?:在)?哪(?:间|个)(?:屋|室|房|会议室|教室|会谈间|厅|场馆|地方|地点)(?:开始|开讲|开会|上课|举办|开|办|上|呢)?|"
        r"在哪(?:儿|里)(?:开始|开讲|开会|上课|举办|开|办|上|呢)?|"
        r"(?:由)?谁(?:主讲|来讲|讲授|主持|带队)(?:呢)?)"
        r"(?:[，,、]\s*(?:具体)?(?:定在|约在|是在|在)?(?:几点(?:钟)?|哪(?:间|个)(?:屋|室|房|会议室|教室|厅|地点)|在哪(?:儿|里)|谁(?:主讲|来讲))[^？?。！!]{0,6})?"
        r"[?？。！!]*$",
        re.IGNORECASE,
    )
    _GENERIC_SUBJECTS = {
        "项目", "合同", "风险", "问题", "资料", "文件", "文档", "记录", "方案",
        "流程", "规则", "agent", "智能体", "模型", "这个", "那个", "它", "其",
    }

    _COUNT_CLASSIFIERS = (
        r"(?:个|项|条|种|次|起|例|笔|家|名|位|人|份|章|页|"
        r"风险|问题|功能|步骤|文件|笔记|文档|记录|资料|来源|证据|标签|分类)"
    )

    _FIELD_PATTERNS = (
        ("date", r"(?:日期|时间|何时|什么时候|几点|几号|哪一年|哪天|哪日|周几|星期几|期限|截止|上线)"),
        ("amount", r"(?:金额|预算|价格|费用|成本|餐补|补贴|万|元|%|比例|阈值)"),
        (
            "size",
            r"(?:模型|权重|文件|安装包|索引|数据库).{0,8}(?:多大|大小|体积|容量|占用)"
            r"|(?:多大|大小|体积|容量|占用).{0,8}(?:模型|权重|文件|安装包|索引|数据库)",
        ),
        ("owner", r"(?:谁|哪位|负责人|责任人|联系人|对接人|角色|由谁|谁来)"),
        ("transport", r"(?:哪趟|哪班|哪列|哪架|车次|航班|高铁|动车|列车|回来那趟|过去那趟|返程|回程|去程)"),
        ("spec", r"(?:底色|颜色|配色|色号|材质|纸张|尺寸|规格|格式|版式|型号)"),
        ("function", r"(?:核心功能|功能|作用|能做什么|做什么)"),
        ("scenario", r"(?:适用场景|使用场景|什么场景|何时使用)"),
        ("risk", r"(?:风险|缺口|问题|隐患)"),
        ("status", r"(?:状态|进度|是否完成|有没有)"),
        ("action", r"(?:下一步|怎么办|怎么做|怎么收|如何处理|措施|行动项)"),
        ("definition", r"(?:是什么|是啥|什么意思|定义|怎么回事)"),
    )

    @classmethod
    def resolve(cls, question: str, history: Iterable[object] | None = None) -> QueryUnderstanding:
        original = str(question or "").strip()
        normalized = cls.normalize(original)
        prior = cls._recent_user_question(history, normalized)
        prior_answer = cls._recent_assistant_answer(history)
        continuation_reason = cls._continuation_reason(normalized)
        ambiguous_cands = cls._extract_ambiguous_prior_subjects(prior, prior_answer) if (prior and continuation_reason) else ()
        ambiguous_prior = len(ambiguous_cands) >= 2 or (cls._has_ambiguous_prior_subjects(prior, prior_answer) if (prior and continuation_reason) else False)
        dir_rewrite = cls._rewrite_directional_trip_followup(prior, normalized) if (prior and continuation_reason and not ambiguous_prior) else None
        subject = (
            dir_rewrite[0]
            if dir_rewrite is not None
            else (cls._subject_from_question(prior, for_new_metric=cls._asks_distinct_metric(normalized)) if (prior and continuation_reason and not ambiguous_prior) else "")
        )
        qualifier = cls._contextual_state_qualifier(prior) if subject and dir_rewrite is None else ""
        if qualifier and not re.search(r"(?:红色|橙色|黄色|蓝色|绿色)", normalized):
            subject = f"{subject}{qualifier}"

        confidence = 0.0
        mode = "single_turn"
        reason = "complete_current_question"
        if ambiguous_prior:
            reason = "ambiguous_history_subjects"
            subject = ""
        elif prior and continuation_reason and cls._usable_subject(subject):
            confidence = 0.95 if continuation_reason == "deictic_reference" else 0.9
            mode = "contextual_followup"
            reason = continuation_reason
        elif continuation_reason and not prior:
            reason = "followup_without_history"
        elif continuation_reason:
            reason = "history_subject_not_reliable"

        if mode == "contextual_followup":
            rewritten_turn = (
                dir_rewrite[1]
                if dir_rewrite is not None
                else cls._inject_subject_into_followup(subject, normalized, prior=prior, prior_answer=prior_answer)
            )
            retrieval = rewritten_turn
            evidence_question = rewritten_turn
            contract_question = rewritten_turn
        else:
            subject = ""
            retrieval = normalized
            evidence_question = normalized
            contract_question = normalized

        entities = cls._entities(normalized, subject)
        aliases = cls._aliases(normalized, entities)
        req_fields = cls._requested_fields(normalized) or (cls._requested_fields(retrieval) if mode == "contextual_followup" else ())
        return QueryUnderstanding(
            original_query=original,
            normalized_query=normalized,
            retrieval_query=retrieval,
            evidence_question=evidence_question,
            contract_question=contract_question,
            mode=mode,
            subject=subject,
            confidence=confidence,
            reason=reason,
            entities=entities,
            requested_fields=req_fields,
            operation=cls._operation(normalized),
            time_expressions=cls._time_expressions(normalized),
            aliases=aliases,
            prior_user_question=prior if mode == "contextual_followup" else "",
            ambiguous_candidates=ambiguous_cands if ambiguous_prior else (),
        )

    @staticmethod
    def normalize(text: str) -> str:
        value = unicodedata.normalize("NFKC", str(text or "")).replace("\u00a0", " ")
        value = re.sub(r"\s+", " ", value).strip()
        # A boundary space before Agent/AI/RAG/OCR is a presentation choice,
        # not a semantic distinction.  Canonicalising it prevents users from
        # needing to remember whether the imported table contained a space.
        # Chinese field words may follow directly; Unicode \b would reject
        # that boundary, while ASCII continuations still belong to the name.
        value = re.sub(
            r"(?<=[\u3400-\u9fffA-Za-z0-9_\-])\s+(?=(?:Agent|AI|RAG|OCR)(?![A-Za-z0-9_\-]))",
            "",
            value,
            flags=re.IGNORECASE,
        )
        return value

    @classmethod
    def _recent_user_question(cls, history: Iterable[object] | None, current: str) -> str:
        items = list(history or [])[-8:]
        for item in reversed(items):
            if isinstance(item, dict):
                if str(item.get("role", "user")).lower() != "user":
                    continue
                content = item.get("content", "")
            elif isinstance(item, str):
                content = item
            else:
                continue
            candidate = cls.normalize(str(content))[:300]
            if candidate and candidate != current:
                return candidate
        return ""

    @classmethod
    def _recent_assistant_answer(cls, history: Iterable[object] | None) -> str:
        items = list(history or [])[-8:]
        for item in reversed(items):
            if isinstance(item, dict) and str(item.get("role", "")).lower() == "assistant":
                cand = cls.normalize(str(item.get("content", "")))[:400]
                if cand:
                    return cand
        return ""

    _NON_EMPTY_CLASSIFIER_OR_NOUN = (
        r"(?:(?:个|辆|台|只|间|处|座|条|项|份|笔|套|批|款|种|家|组|班|架|艘|枚|笼|罐|单|名|位|盘|匣|箱|盒|管|片|本|册|张|扇|道|口|栋|层|排|列|号|天|日|场|堂|节|门|趟|次)"
        r"(?:(?:合作|签约|对接|参展|外派|驻场|目标|相关|借用|临时)?(?:工位|车辆|车|高铁|动车|列车|航班|设备|器材|机器|仪器|探头|项目|方案|对象|样品|样张|卷册|展箱|线路|展厅|讲堂|课程|课|会议|会|科室|班组|教研室|专项组|柜台|冷柜|窗口|泊位|房间|会议室|教室|会谈间|场馆|展馆|美术馆|科技馆|文化馆|供应商|服务商|快印店|机构|门店|店|书店|公司|客户|单位|馆|社|坊|同事|讲师|人员|记录|台账|额度|配额|门|窑|炉|钵|轮))?"
        r"|(?:(?:合作|签约|对接|参展|外派|驻场|目标|相关|借用|临时)?(?:工位|车辆|车|高铁|动车|列车|航班|设备|器材|机器|仪器|探头|项目|方案|对象|样品|样张|卷册|展箱|线路|展厅|讲堂|课程|课|会议|会|科室|班组|教研室|专项组|柜台|冷柜|窗口|泊位|房间|会议室|教室|会谈间|场馆|展馆|美术馆|科技馆|文化馆|供应商|服务商|快印店|机构|门店|店|书店|公司|客户|单位|馆|社|坊|同事|讲师|人员|记录|台账|额度|配额|门|窑|炉|钵|轮)))"
    )

    @classmethod
    def _asks_distinct_metric(cls, normalized: str) -> bool:
        m_lead = re.match(
            rf"^(?:请问|帮我(?:查下|算下|看看|瞅一眼)\s*)?"
            rf"(?:那(?:么)?\s*)?(?:它(?:们|的)?|其|(?:这|那|该|此|另一){cls._NON_EMPTY_CLASSIFIER_OR_NOUN})(?:\s*呢|\s*的)?[，,\s]*(.+)$",
            normalized,
        )
        if not m_lead:
            return False
        tail = re.sub(r"\s+", "", m_lead.group(1))
        return len(tail) >= 4 and not bool(re.match(r"^(?:原因|依据|为什么|为何|怎么办|如何处理)[?？。！!]*$", tail))

    @classmethod
    def _extract_ambiguous_prior_subjects(cls, prior_q: str, prior_ans: str = "") -> tuple[str, ...]:
        q = cls.normalize(prior_q)
        codes = list(dict.fromkeys(re.findall(r"[A-Za-z]{1,8}[-_]\d+", q)))
        if len(codes) >= 2:
            return tuple(codes)
        core = re.sub(r"^(?:在|翻下|查下|看下|帮我查)?[^，,？?。]{2,14}?(?:里|中|上|内)[，,\s]+", "", q)
        core = re.sub(r"^(?:请问|帮我(?:查下|算下|核对|看看|对比|比较)?)\s*", "", core)
        core = re.sub(
            r"^(?:\d{4}\s*年)?\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*月(?:\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号]|份)?(?:当天|当日)?[，,\s]*",
            "",
            core,
        )
        subj_zone = re.split(r"的|各[是差有朝往实占余超]|分别|各自|是多少|是偏|往哪|朝哪|怎么|如何|在哪个|去哪个|送哪个", core, maxsplit=1)[0].strip()
        parts = [p.strip() for p in re.split(r"\s*(?:和|与|及|、|跟|对比|相比)\s*", subj_zone) if p.strip()]
        cleaned = []
        for p in parts:
            p_clean = re.sub(r"^(?:只|单|请|先|把)?(?:对照|对比|比较|查看|核对|算下|查下)?", "", p).strip()
            p_clean = re.sub(
                r"^(?:\d{4}\s*年)?\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*月(?:\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号]|份)?[，,\s]*",
                "",
                p_clean,
            ).strip()
            if re.search(r"谁|啥|什么|哪|几|多少|怎么|如何|何时", p_clean):
                continue
            if 2 <= len(p_clean) <= 14 and p_clean not in cls._GENERIC_SUBJECTS and p_clean not in cleaned:
                cleaned.append(p_clean)
        return tuple(cleaned) if len(cleaned) >= 2 else ()

    @classmethod
    def _has_ambiguous_prior_subjects(cls, prior_q: str, prior_ans: str = "") -> bool:
        if len(cls._extract_ambiguous_prior_subjects(prior_q, prior_ans)) >= 2:
            return True
        q = cls.normalize(prior_q)
        if re.search(r"两(?:台|单|组|班|艘|个|家|处|间|只|箱|盘|匣)|哪(?:两|几)(?:台|单|组|班|艘|个|箱|盘|匣)", q):
            return True
        return False

    @classmethod
    def _rewrite_directional_trip_followup(cls, prior: str, normalized: str) -> tuple[str, str] | None:
        """Switch outbound <-> return leg cleanly without leaking the prior leg's predicate into the new query."""
        p_norm = cls.normalize(prior)
        f_norm = cls.normalize(normalized)
        asks_return = bool(re.search(r"回来|回程|返程|回去|归程", f_norm))
        asks_outbound = bool(re.search(r"去程|去的时候|过去那(?:趟|班)|出发那(?:趟|班)", f_norm))
        if not (asks_return ^ asks_outbound):
            return None
        first_clause_f, *extra_clauses_f = [c.strip() for c in re.split(r"[，,]", f_norm) if c.strip()]
        extra_tail_str = ("，" + "，".join(extra_clauses_f)) if extra_clauses_f else ""
        month_pat = r"(?:(?:20\d{2}年)?(?:1[0-2]|0?[1-9]|十一|十二|[一二三四五六七八九十])月(?:份|上旬|中旬|下旬|初|中|底|末)?)?"
        act_pat = (
            r"(?:(?:去)?(?:出差|开会|参展|培训|拜访|学习|联调|调光|进修|驻场|考察|审计|调研|观摩|交流|"
            r"巡检|验收|复核|盘点|值守|排练|比赛|答辩|签约|对接|走访|回访|支援|保障|布展|撤展|取件|送检|办事|讲课|授课|宣讲|采访|拍摄|看展|听课|报到|述职)"
            r"[\u4e00-\u9fff]{0,4}?)?"
        )
        if asks_return:
            m_attr = re.search(
                r"(?:回来|回程|返程|回去)(?:那(?:趟|班|列|架|艘))?\s*(?P<tail>(?:是|在|定在|约在|排在)?(?:几点|什么时候|何时|在哪个|从哪个|哪天|哪一天|几号|几月几号|星期几|周几).*)$",
                first_clause_f,
            )
            m_out = re.match(
                rf"^(?:请问|帮我(?:查下|看看)\s*)?(?P<who>[\u4e00-\u9fffA-Za-z0-9]{{2,12}}?)"
                rf"{month_pat}"
                rf"(?:这(?:一)?(?:趟|次)|那(?:一)?(?:趟|次)|本次|这次)?(?:去|前往|赴|飞|到)"
                rf"(?P<dest>[\u4e00-\u9fff]{{2,10}}?){act_pat}"
                r"(?:[，,\s]*(?:去程)?(?:坐|订|乘|搭|选)?(?:的)?(?:是)?(?:哪|什么)(?P<veh>(?:趟|班|列|架|艘|次)?(?:车|高铁|动车|列车|航班|飞机|船|渡船|轮船)?)|[，,\s]*的?去程)",
                p_norm,
            )
            if m_out:
                who = m_out.group("who").strip()
                dest = m_out.group("dest").strip()
                veh = (m_out.group("veh") or "趟车").strip() or "趟车"
                if len(veh) == 1 and veh in ("趟", "班", "列", "架", "艘"):
                    veh = veh + ("航班" if veh == "架" else ("船" if veh == "艘" else "车"))
                subj = f"{who}（{dest}行程）"
                if m_attr:
                    tail_s = m_attr.group("tail")
                    end_p = "" if (extra_tail_str or tail_s.endswith(("?", "？"))) else "？"
                    return subj, f"{who}从{dest}回来（返程）{tail_s}{extra_tail_str}{end_p}"
                end_p = "" if extra_tail_str else "？"
                return subj, f"{who}从{dest}回来（返程）坐的是哪{veh}{extra_tail_str}{end_p}"
            if "去程" in p_norm:
                base_s = cls._subject_from_question(p_norm, for_new_metric=True).replace("去程", "").strip(" 的")
                if cls._usable_subject(base_s):
                    if m_attr:
                        tail_s = m_attr.group("tail")
                        end_p = "" if (extra_tail_str or tail_s.endswith(("?", "？"))) else "？"
                        return base_s, f"{base_s}返程（回来那趟）{tail_s}{extra_tail_str}{end_p}"
                    end_p = "" if extra_tail_str else "？"
                    return base_s, f"{base_s}返程（回来那趟）坐的是哪趟车{extra_tail_str}{end_p}"
        if asks_outbound:
            m_attr_out = re.search(
                r"(?:去程|去的时候|过去那(?:趟|班|艘))\s*(?P<tail>(?:是|在|定在|约在|排在)?(?:几点|什么时候|何时|在哪个|从哪个|哪天|哪一天|几号|几月几号|星期几|周几).*)$",
                first_clause_f,
            )
            m_ret = re.match(
                rf"^(?:请问|帮我(?:查下|看看)\s*)?(?P<who>[\u4e00-\u9fffA-Za-z0-9]{{2,12}}?)"
                rf"{month_pat}"
                rf"(?:这(?:一)?(?:趟|次)|那(?:一)?(?:趟|次)|本次|这次)?从(?P<dest>[\u4e00-\u9fff]{{2,10}}?)"
                rf"{act_pat}[，,\s]*(?:回来|回程|返程|回去)"
                r"(?:(?:坐|订|乘|搭|选)?(?:的)?(?:是)?(?:哪|什么)(?P<veh>(?:趟|班|列|架|艘|次)?(?:车|高铁|动车|列车|航班|飞机|船|渡船|轮船)?))?",
                p_norm,
            )
            if m_ret:
                who = m_ret.group("who").strip()
                dest = m_ret.group("dest").strip()
                veh = (m_ret.group("veh") or "趟车").strip() or "趟车"
                if len(veh) == 1 and veh in ("趟", "班", "列", "架", "艘"):
                    veh = veh + ("航班" if veh == "架" else ("船" if veh == "艘" else "车"))
                subj = f"{who}（{dest}行程）"
                if m_attr_out:
                    tail_s = m_attr_out.group("tail")
                    end_p = "" if (extra_tail_str or tail_s.endswith(("?", "？"))) else "？"
                    return subj, f"{who}去{dest}（去程）{tail_s}{extra_tail_str}{end_p}"
                end_p = "" if extra_tail_str else "？"
                return subj, f"{who}去{dest}（去程）坐的是哪{veh}{extra_tail_str}{end_p}"
            if "返程" in p_norm or "回程" in p_norm:
                base_s = cls._subject_from_question(p_norm, for_new_metric=True).replace("返程", "").replace("回程", "").strip(" 的")
                if cls._usable_subject(base_s):
                    if m_attr_out:
                        tail_s = m_attr_out.group("tail")
                        end_p = "" if (extra_tail_str or tail_s.endswith(("?", "？"))) else "？"
                        return base_s, f"{base_s}去程{tail_s}{extra_tail_str}{end_p}"
                    end_p = "" if extra_tail_str else "？"
                    return base_s, f"{base_s}去程坐的是哪趟车{extra_tail_str}{end_p}"
        return None

    @classmethod
    def _inject_subject_into_followup(cls, subject: str, normalized: str, *, prior: str = "", prior_answer: str = "") -> str:
        # Event-date anaphor: inherit confirmed event subject and uniquely bound date from prior_answer
        m_day = re.match(
            r"^(?:请问|帮我(?:查下|看看|瞅一眼)\s*)?(?:那(?:么)?\s*)?(?:那天|当天|那日|那一日)[，,\s]*(.+)$",
            normalized,
        )
        if m_day:
            rest_day = m_day.group(1).strip()
            prior_dates = []
            if prior_answer and not re.search(r"未提及|未说明|未记载|无法确定|不清楚", prior_answer):
                ans_clauses = [c.strip() for c in re.split(r"[，,；;。！？!?\n]+", prior_answer) if c.strip()]
                subj_core = re.sub(r"^(?:\d{4}年)?[一二三四五六七八九十\d]{1,2}月(?:份)?的?", "", subject).strip()
                subj_grams = {subj_core[i:i + 2] for i in range(max(0, len(subj_core) - 1))} if len(subj_core) >= 2 else set()
                has_subj_clause = any(any(g in cl for g in subj_grams) for cl in ans_clauses) if subj_grams else False
                for cl in ans_clauses:
                    cl_dates = re.findall(r"(?:\d{4}\s*年)?\d{1,2}\s*月\s*\d{1,2}\s*[日号]", cl)
                    if not cl_dates:
                        continue
                    if has_subj_clause and len(ans_clauses) >= 2 and not any(g in cl for g in subj_grams):
                        continue
                    prior_dates.extend(cl_dates)
                prior_dates = list(dict.fromkeys(prior_dates))
            dt_tag = f"（{prior_dates[0]}）" if len(prior_dates) == 1 and prior_dates[0] not in subject else ""
            return f"{subject}{dt_tag}{rest_day}"

        # When follow-up starts with an entity pronoun/demonstrative,
        # replace that anaphoric opener directly with the recovered subject so the new metric stands cleanly.
        m_lead = re.match(
            rf"^(?:请问|帮我(?:查下|算下|看看|瞅一眼)\s*)?"
            rf"(?:那(?:么)?\s*)?(?:它(?:们|的)?|其|(?:这|那|该|此){cls._NON_EMPTY_CLASSIFIER_OR_NOUN})(?:\s*呢)?[，,\s]*(.+)$",
            normalized,
        )
        if m_lead:
            rest = m_lead.group(1).strip()
            if rest and len(rest) >= 3 and not re.match(r"^(?:原因|依据|呢)[?？。！!]*$", rest):
                sep = "" if rest.startswith("的") else ("，" if re.match(r"^(?:换问|改看|改问|再看|再查)", rest) else "的")
                return f"{subject}{sep}{rest}"
        return f"关于{subject}，{normalized}"

    @classmethod
    def is_subjectless_field_ellipsis(cls, question: str) -> bool:
        compact = re.sub(r"\s+", "", cls.normalize(question))
        if not compact or len(compact) > 22:
            return False
        if re.search(r"[A-Za-z0-9]|[《【「“]|哪些|所有|全部|一共|总共|多少条|几篇|今天|昨天|最近|模型|索引|笔记|数据库", compact):
            return False
        if len(compact) <= 12 and cls._SUBJECTLESS_DEADLINE_FIELD.fullmatch(compact):
            return True
        return bool(cls._SUBJECTLESS_EVENT_FOLLOWUP.fullmatch(compact))

    @classmethod
    def _continuation_reason(cls, question: str) -> str:
        compact = re.sub(r"\s+", "", question)
        if not compact or cls._AMBIGUOUS_ACTION.fullmatch(compact):
            return ""
        if cls.is_unbound_pronoun_query(question):
            return "deictic_reference"
        if re.match(r"^(?:那(?:么)?(?!次演示)|它|其|这个|那个|这家|那家|该|上述|前述|这里|其中|这笔|那笔|这条|那条|这份|那份|这项|那项)", compact, re.IGNORECASE):
            return "deictic_reference"
        if cls._ELLIPTICAL_START.search(compact):
            return "elliptical_continuation"
        if cls.is_subjectless_field_ellipsis(question):
            return "field_ellipsis"
        if len(compact) <= 18 and cls._FIELD_ONLY.fullmatch(compact):
            return "field_ellipsis"
        return ""

    @classmethod
    def is_unbound_pronoun_query(cls, question: str) -> bool:
        """True when a single-turn query uses a leading anaphoric pronoun/demonstrative without naming its subject."""
        text = cls.normalize(question).strip()
        if not text:
            return False
        if re.search(r'[《【「“][^》】」”]{2,}[》】」”]|[A-Za-z]{2,}(?:[-_]?\d+)?', text):
            return False
        compact = re.sub(r'\s+', '', text)
        clauses = [c for c in re.split(r'[，,。；;？?!！]', compact) if c]
        if len(clauses) >= 2 and not re.match(r'^(?:请问|帮我(?:查下|算下|看看|瞅一眼)|那(?:么)?)?(?:它|其|他|她|这|那|该|此|另一)', clauses[0]):
            return False
        m = re.match(
            rf'^(?:请问|帮我(?:查下|算下|看看|瞅一眼)|那(?:么)?)?'
            rf'(?P<pron>它(?:们)?|他(?:们)?|她(?:们)?|其|(?:这|那|该|此|另一){cls._ANAPHOR_NOUN_CLASSIFIERS})'
            r'(?P<tail>.+)$',
            compact,
        )
        if not m:
            return False
        tail = m.group('tail')
        return bool(re.match(
            r'^(?:呢|的|[，,]|现在|目前|当前|今天|当日|当天|本月|当月|本季|当季|春季|夏季|秋季|冬季|本账期|'
            r'(?:一|二|三|四|五|六|七|八|九|十|十一|十二|\d{1,2})月(?:份)?|'
            r'最(?:迟|晚|早|后|多|少|高|低)?|几点|何时|什么时候|多久|多长|改看|改问|'
            r'到底|究竟|还|一共|总共|还能|还有|剩|余|可用|够|差|超|偏|走|湿|温|横|音|回|根|色|'
            r'是|在|要|需|用|应|得|该|能|可|会|按|归|找|由|交|送|放|搁|去|到|跟|接|停|继|重|'
            r'怎么|如何|咋|啥|哪|多少|几)',
            tail,
        ))

    @classmethod
    def _subject_from_question(cls, question: str, *, for_new_metric: bool = False) -> str:
        raw_norm = cls.normalize(question).strip(" ?？。!！,，;；:：")
        if not raw_norm:
            return ""
        primary = re.split(r'[?？。!！；;]', raw_norm, maxsplit=1)[0].strip()
        text = primary or raw_norm

        entity_match = re.search(
            r"(?<![A-Za-z0-9_\-])([\u3400-\u9fffA-Za-z0-9_.+\-]{2,40}(?:Agent|智能体))"
            r"(?![A-Za-z0-9_\-])",
            text,
            flags=re.IGNORECASE,
        )
        if entity_match:
            return entity_match.group(1)

        # Strip leading container/record locative ("晚班测琴记录里，", "在巡演台账中，") when followed by a concrete clause
        loc_m = re.match(r"^(?:在|翻下|查下|看下|帮我查)?[^，,]{2,16}?(?:里|中|上|内)[，,\s]+(.+)$", text)
        if loc_m and len(loc_m.group(1).strip()) >= 3:
            text = loc_m.group(1).strip()

        # If the prior question is a multi-clause compound question, isolate the first clause only when
        # the second clause does not introduce an independent competing organization/venue/event subject!
        comma_parts = [c.strip() for c in re.split(r"[，,]", text) if c.strip()]
        if len(comma_parts) >= 2 and len(comma_parts[0]) >= 4 and re.search(
            r"谁|哪|什么|啥|几|多少|怎么|如何|何时|是否|能不能|要不要|吗$",
            comma_parts[0],
        ):
            if for_new_metric and not re.search(r"这家|那家|该|其|它|他|她|店里|馆里|室里|这本|那本|这册|那册", comma_parts[1]):
                m_ent2 = re.match(
                    r"^(?:请问|那|另外)?(?P<e2>[\u4e00-\u9fff]{2,10}?(?:展|铺|店|馆|社|坊|室|站|处|部|局|院|司|厂|队|班|组|课|会|中心|工坊|书店|市集|剧场|茶馆|花房|校区))(?:的|那边|这边|找谁|是谁|在哪|几点|多少)",
                    comma_parts[1],
                )
                if m_ent2 and m_ent2.group("e2") not in comma_parts[0]:
                    return ""
            text = comma_parts[0]

        special = re.match(r"^(.{1,30}?)是(?:距离|位于|属于).+?(?:第几|哪里|什么)", text)
        if special:
            text = special.group(1)
        else:
            marker = re.search(
                r"(?:对[\u4e00-\u9fff]{1,8}有(?:什么|啥|哪些)|在(?:什么|啥)(?:前提|条件|情况)下|(?:得|要|须)?满足(?:什么|啥)(?:前提|条件|要求)|"
                r"(?:什么|啥)(?:前提|条件|要求)|是[^，,？?]{1,10}还是|[\u4e00-\u9fff]{1,6}还是[\u4e00-\u9fff]{1,6}|是什么意思|是多少|为多少|是什么|是啥|"
                r"啥意思|什么意思|有何含义|能做什么|可以做什么|适合什么场景|有什么特点|什么时候|何时|"
                r"是哪天|哪天|哪日|几号|星期几|周几|哪趟|哪班|哪列|哪架|(?:坐|订|乘|搭)(?:的)?是哪|"
                r"谁是|是谁|哪位是|找哪位|哪位|找谁|归谁|由谁|用什么|用啥|什么底色|什么颜色|什么材质|什么格式|什么规格|什么型号|叫什么|叫啥|"
                r"在楼里|在什么位置|啥位置|"
                r"需要哪些|有哪些|有几个|有多少|还可用|还能撑|还能|还剩|余下|几点|哪里|哪儿|搁哪|放哪|交哪|送哪|去哪|哪个|哪份|"
                r"怎么|如何|咋办|咋弄|咋算|咋处置|为什么|为何|为啥|差多少|差几|各差|偏高|偏低|偏快|偏慢|偏紧|偏松|"
                r"是否|能否|要不要|需不需要|能不能|算不算|换没换|改没改|偏没偏|超没超|来得及|行不行|够不够|对不对|什么座位|什么角色|什么功能|什么场景|第几)",
                text,
                flags=re.IGNORECASE,
            )
            if marker:
                text = text[:marker.start()]

        text = re.sub(r"^(?:请问|请介绍|请说明|请解释|帮我看看|帮我查|我想知道)", "", text)
        text = re.sub(r"(?:现在|当前)(?=(?:的)?(?:风险|情况|状态|信息)$)", "", text)
        text = re.sub(
            r"(?:红色|橙色|黄色|蓝色|绿色)(?:预警|状态|等级|阈值)?$",
            "",
            text,
        )
        text = re.sub(r"\b\d+(?:\.\d+)?\s*(?:万|万元|元|%|小时|天|日|年)\b", "", text)
        text = re.sub(r"\s+", " ", text).strip(" 的?？。!！,，;；:：")
        if len(text) >= 4:
            text = re.sub(r"(?:那边|这边|这头|那头|这块|那块)$", "", text).strip(" 的")
        # If the follow-up asks about a distinct new metric/field after the prior turn asked <Entity>的<OldMetric>,
        # strip the old trailing attribute after the first '的' so the old metric does not contaminate the new question!
        if for_new_metric and "的" in text:
            head_ent, tail_attr = text.split("的", 1)
            head_clean = head_ent.strip()
            head_compact = re.sub(r"\s+", "", head_clean)
            is_temporal_modifier = bool(
                re.fullmatch(
                    r"(?:\d{4}年)?(?:[一二三四五六七八九十\d]{1,2}月(?:份|初|中|底|末)?|本周|上周|下周|周[一二三四五六日天]|星期[一二三四五六日天]|春季|夏季|秋季|冬季|今年|去年|上半年|下半年|本季|当月|今天|明天|昨天)",
                    head_compact,
                )
            )
            if (
                not is_temporal_modifier
                and 2 <= len(head_compact) <= 14
                and head_clean not in cls._GENERIC_SUBJECTS
                and len(tail_attr.strip()) >= 1
            ):
                text = head_clean
        return text[:80]

    @classmethod
    def _contextual_state_qualifier(cls, question: str) -> str:
        """Keep a prior colour state unless the current turn replaces it.

        ``红色预警`` can be the condition that identifies a requested threshold,
        while ``那绿色呢`` explicitly replaces that condition.  The stable
        subject extractor removes colour states, so this helper restores only
        the bounded qualifier needed by an otherwise elliptical continuation.
        """
        matches = re.findall(
            r"(?:红色|橙色|黄色|蓝色|绿色)(?:预警|状态|等级|阈值)?",
            cls.normalize(question),
        )
        return matches[-1] if matches else ""

    @classmethod
    def _usable_subject(cls, subject: str) -> bool:
        compact = re.sub(r"\s+", "", subject).strip().casefold()
        return len(compact) >= 2 and compact not in cls._GENERIC_SUBJECTS

    @classmethod
    def preceding_question_names_field(cls, text: str, start: int, field: str, title_match=None) -> bool:
        """Resolve a demonstrative field only against the preceding question in this message."""
        parts=re.split(r'[?？!！。；;]',text[:start])
        if len(parts)<2 or parts[-1].strip():
            return False
        previous=parts[-2].strip()
        if not previous or re.search(r'这[个项份笔条]|那[个项份笔条]|哪[个项份笔条]|^(?:其|该|此|它)',previous):
            return False
        subject=cls._subject_from_question(previous)
        if (not cls._usable_subject(subject) or len(subject) < 4
                or subject.split('的', 1)[0] in cls._GENERIC_SUBJECTS or field not in cls._requested_fields(previous)
                or re.search(r'各自|分别|哪家|哪些|哪份', previous)):
            return False
        if re.search(r'(?:.{2,}的.{2,}|[A-Za-z0-9]|[《「“])', subject):
            return True
        return bool(title_match and title_match(subject))

    @classmethod
    def _entities(cls, question: str, subject: str) -> tuple[str, ...]:
        text = f"{subject} {question}".strip()
        matches = re.findall(
            r"(?<![A-Za-z0-9_\-])[\u3400-\u9fffA-Za-z0-9_.+\-]{2,40}(?:Agent|智能体)"
            r"(?![A-Za-z0-9_\-])",
            text,
            flags=re.IGNORECASE,
        )
        matches += re.findall(r"\b[A-Z][A-Z0-9_-]{1,31}\b", text)
        return tuple(dict.fromkeys(item.strip() for item in matches if item.strip()))

    @classmethod
    def _requested_fields(cls, question: str) -> tuple[str, ...]:
        fields = [
            name
            for name, pattern in cls._FIELD_PATTERNS
            if re.search(pattern, question, re.IGNORECASE)
        ]
        if cls._is_count_question(question):
            fields.insert(0, "count")
        return tuple(fields)

    @classmethod
    def _operation(cls, question: str) -> str:
        if re.search(r"(?:区别|不同|相同|相比|比较|一样吗|各自)", question):
            return "compare"
        if cls._is_count_question(question):
            return "count"
        if re.search(r"(?:哪些|列出|清单|分别)", question):
            return "list"
        if re.search(r"(?:是否|是不是|能否|可以吗|吗[?？。！!]*)$", question):
            return "boolean"
        if re.search(r"(?:是什么|是啥|什么意思|定义|怎么回事)", question):
            return "definition"
        if re.search(r"(?:为什么|为何)", question):
            return "why"
        from .retained.reading_contract import needs_calculation
        if needs_calculation(question):
            return "calculate"
        return "lookup"

    @classmethod
    def _is_count_question(cls, question: str) -> bool:
        """Distinguish enumeration counts from scalar ``多少`` questions.

        ``多少`` is also used for durations, amounts, percentages, thresholds,
        and sizes. Treating every occurrence as a count weakens evidence
        selection because the downstream contract starts looking for a list
        cardinality instead of the requested scalar value.
        """
        compact = re.sub(r"\s+", "", str(question or ""))
        if not compact:
            return False
        if re.search(rf"(?:几{cls._COUNT_CLASSIFIERS}|多少{cls._COUNT_CLASSIFIERS})", compact):
            return True
        if "数量" in compact:
            return True
        if re.search(r"(?:一共|总共)(?:有)?(?:多少)?", compact):
            scalar_markers = re.search(
                r"(?:耗时|时长|延迟|响应时间|期限|金额|预算|价格|费用|成本|"
                r"比例|比率|率|阈值|上限|下限|大小|体积|容量|占用|"
                r"毫秒|秒|分钟|小时|天|日|周|月|年|元|万|%|％|GB|MB)",
                compact,
                flags=re.IGNORECASE,
            )
            return scalar_markers is None
        return False

    @staticmethod
    def _time_expressions(question: str) -> tuple[str, ...]:
        patterns = (
            r"\d{4}\s*年(?:\s*\d{1,2}\s*月(?:\s*\d{1,2}\s*[日号])?)?",
            # Keep a date token separate from business identifiers such as
            # ``HT-2026-021``.  The old permissive pattern backtracked to
            # ``2026-02`` inside that identifier, which incorrectly routed a
            # contract-row lookup through temporal/definition safeguards.
            r"(?<![A-Za-z0-9_-])\d{4}[-/](?:0?[1-9]|1[0-2])"
            r"(?:[-/](?:0?[1-9]|[12]\d|3[01]))?(?![A-Za-z0-9_-])",
            r"\d+(?:\.\d+)?\s*(?:分钟|小时|天|周|个月|月|年)",
            r"(?:今天|昨天|明天|本周|上周|下周|本月|上月|下月|最近\d+天|上线前|发布前|到期前)",
        )
        found: list[str] = []
        for pattern in patterns:
            found.extend(re.findall(pattern, question))
        return tuple(dict.fromkeys(found))

    @classmethod
    def _aliases(cls, question: str, entities: tuple[str, ...]) -> tuple[str, ...]:
        aliases: list[str] = []
        for entity in entities:
            compact = re.sub(r"\s+", "", entity)
            spaced = re.sub(r"(?i)(?<!\s)(Agent|AI|RAG|OCR)$", r" \1", compact)
            for value in (compact, spaced):
                if value and value.casefold() != question.casefold() and value not in aliases:
                    aliases.append(value)
        return tuple(aliases[:4])
