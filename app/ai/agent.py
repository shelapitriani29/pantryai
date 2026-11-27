import json
import re
from datetime import timedelta
from app.extensions import db
from app.models import AIActionLog, PantryItem, PendingAIAction
from app.models.base import utcnow
from app.ai.prompts import AGENT_SYSTEM_PROMPT
from app.ai.providers import get_llm_provider
from app.ai.tools import TOOL_REGISTRY
from app.services.chat_service import ChatService
from app.utils.validators import ALLOWED_UNITS, clean_text, parse_positive_float, parse_positive_int


class PantryAgent:
    """AI Agent orchestrating tool calling, multi-step automation, confirmations, and audit logs."""

    @staticmethod
    def _build_preview(tool_name: str, args: dict, user_id: int) -> str:
        if tool_name == "add_pantry_item":
            return f"Tambah ke Pantry: {args.get('name')} ({args.get('quantity', 1)} {args.get('unit', 'pcs')})"
        if tool_name == "update_pantry_item":
            target = args.get("name") or f"ID #{args.get('item_id')}"
            existing = PantryItem.query.filter_by(user_id=user_id).filter(PantryItem.name.ilike(f"%{target}%")).first()
            before = f"{existing.quantity} {existing.unit}" if existing else "stok saat ini"
            after = f"{args.get('quantity', existing.quantity if existing else '?')} {args.get('unit', existing.unit if existing else '')}".strip()
            return f"Ubah stok {target}: {before} -> {after}"
        if tool_name == "delete_pantry_item":
            return f"HAPUS bahan dari Pantry: {args.get('name') or args.get('item_id')}"
        if tool_name == "add_shopping_item":
            return f"Tambah ke Shopping List: {args.get('name')} ({args.get('quantity', 1)} {args.get('unit', 'pcs')})"
        if tool_name == "add_missing_recipe_ingredients_to_shopping":
            return "Masukkan semua bahan resep yang belum ada di pantry ke Shopping List"
        if tool_name == "delete_shopping_item":
            return f"HAPUS item dari Shopping List: {args.get('name') or args.get('item_id')}"
        if tool_name == "create_meal_plan":
            return f"Buat Meal Plan {args.get('duration_days', 7)} hari ({args.get('servings', 2)} porsi)"
        if tool_name == "create_shopping_list_from_meal_plan":
            return "Buat Shopping List otomatis dari seluruh menu Meal Plan"
        if tool_name == "delete_meal_plan":
            return f"HAPUS Meal Plan #{args.get('plan_id')}"
        if tool_name == "update_user_preferences":
            return f"Perbarui preferensi diet/alergi: {json.dumps(args, ensure_ascii=False)}"
        return f"Jalankan tindakan {tool_name} dengan parameter {json.dumps(args, ensure_ascii=False)}"

    @staticmethod
    def _log_action(
        user_id: int,
        conversation_id: int | None,
        action_name: str,
        args: dict,
        result: dict,
        status: str,
        confirmation_required: bool = False,
        confirmed_at=None,
    ) -> None:
        db.session.add(
            AIActionLog(
                user_id=user_id,
                conversation_id=conversation_id,
                action_name=action_name,
                target_type=result.get("target_type"),
                target_id=str(result.get("target_id")) if result.get("target_id") is not None else None,
                arguments_summary=clean_text(json.dumps(args, ensure_ascii=False), 800),
                result_summary=clean_text(result.get("message") or result.get("error") or json.dumps(result, ensure_ascii=False), 800),
                status=status,
                confirmation_required=confirmation_required,
                confirmed_at=confirmed_at,
            )
        )
        db.session.commit()

    @staticmethod
    def _parse_quantity_unit_items(text: str) -> list[dict]:
        """Parse phrases like 'telur 2 kg dan beras 5 kg' into structured items."""
        units_pattern = "|".join(re.escape(u) for u in ALLOWED_UNITS)
        pattern = re.compile(
            rf"([a-zA-Z\s]+?)\s+(\d+(?:[.,]\d+)?)\s*({units_pattern})\b",
            flags=re.IGNORECASE,
        )
        items = []
        for m in pattern.finditer(text):
            raw_name = m.group(1).strip()
            raw_name = re.sub(r"^(?:tambahkan|tambah|masukkan|beli|stok|ubah|jadi|menjadi|dan|,)+\s*", "", raw_name, flags=re.IGNORECASE).strip()
            if not raw_name:
                continue
            qty = parse_positive_float(m.group(2).replace(",", "."), 1.0)
            unit = m.group(3).lower()
            items.append({"name": raw_name.title(), "quantity": qty, "unit": unit})
        return items

    @staticmethod
    def _plan_deterministic_steps(message: str, conversation) -> list[tuple[str, dict]]:
        msg_l = message.lower().strip()
        steps: list[tuple[str, dict]] = []

        # 1. Delete commands (high risk)
        if any(k in msg_l for k in ("hapus ", "buang ", "delete ")) and "pantry" in msg_l:
            m = re.search(r"(?:hapus|buang|delete)\s+(.+?)(?:\s+dari\s+pantry|$)", msg_l)
            if m:
                steps.append(("delete_pantry_item", {"name": clean_text(m.group(1), 80)}))
                return steps

        # 2. Update stock commands
        if any(k in msg_l for k in ("ubah stok", "update stok", "ganti stok", "set stok")):
            parsed = PantryAgent._parse_quantity_unit_items(msg_l)
            if parsed:
                for p in parsed:
                    steps.append(("update_pantry_item", p))
                return steps

        # 3. Add to pantry commands
        if any(k in msg_l for k in ("tambahkan ", "tambah ", "masukkan ke pantry", "simpan ke pantry")) and "shopping" not in msg_l and "belanja" not in msg_l:
            parsed = PantryAgent._parse_quantity_unit_items(msg_l)
            if parsed:
                for p in parsed:
                    steps.append(("add_pantry_item", p))
                return steps

        # 4. Multi-step Meal Plan + Shopping List + Images
        if any(k in msg_l for k in ("meal plan", "rencana makan", "menu 3 hari", "menu 7 hari", "menu 14 hari", "menu 30 hari", "menu mingguan", "menu harian")):
            dur = 7
            for d in (30, 14, 7, 3):
                if f"{d} hari" in msg_l:
                    dur = d
                    break
            serv_m = re.search(r"(\d+)\s*(?:orang|porsi)", msg_l)
            servings = parse_positive_int(serv_m.group(1), 2) if serv_m else 2
            steps.append(("get_pantry_items", {}))
            steps.append(("get_user_preferences", {}))
            steps.append(("create_meal_plan", {"duration_days": dur, "servings": servings, "include_snack": True}))
            if any(k in msg_l for k in ("shopping", "daftar belanja", "bahan yang kurang", "kurang")):
                steps.append(("create_shopping_list_from_meal_plan", {}))
            return steps

        # 5. Add missing ingredients from current chat recipe to shopping list
        if any(k in msg_l for k in ("shopping list", "daftar belanja")) and any(k in msg_l for k in ("kurang", "masukkan", "tambahkan")):
            parsed = PantryAgent._parse_quantity_unit_items(msg_l)
            if parsed:
                for p in parsed:
                    steps.append(("add_shopping_item", p))
            else:
                steps.append(("add_missing_recipe_ingredients_to_shopping", {}))
            return steps

        # 6. Read pantry / expiring / dashboard queries
        if any(k in msg_l for k in ("kedaluwarsa", "expired", "hampir habis", "stok menipis")):
            steps.append(("get_expiring_ingredients", {}))
            return steps
        if any(k in msg_l for k in ("lihat stok", "cek stok", "isi pantry", "stok saya", "bahan apa saja")):
            steps.append(("get_pantry_items", {}))
            return steps
        if any(k in msg_l for k in ("ringkasan dapur", "statistik", "kondisi pantry")):
            steps.append(("get_dashboard_summary", {}))
            return steps
        if any(k in msg_l for k in ("lihat daftar belanja", "isi shopping list", "belanja saya")):
            steps.append(("get_shopping_list", {}))
            return steps

        # 7. Default: Cooking / Recipe Request -> Read pantry + prefs + Generate & Save Chat Recipe (+ Image!)
        serv_m = re.search(r"(\d+)\s*(?:orang|porsi)", msg_l)
        servings = parse_positive_int(serv_m.group(1), 2) if serv_m else 2
        steps.append(("get_pantry_items", {}))
        steps.append(("get_user_preferences", {}))
        steps.append(("generate_and_save_chat_recipe", {"dish_request": message, "servings": servings, "generate_image": True}))
        return steps

    @staticmethod
    def _execute_planned_steps(user_id: int, conversation, planned_steps: list[tuple[str, dict]]) -> dict:
        executed_results = []
        pending_queue = []
        latest_chat_recipe = None
        last_plan_recipe_ids = []

        for tool_name, args in planned_steps:
            spec = TOOL_REGISTRY.get(tool_name)
            if not spec:
                continue

            needs_confirm = False
            if spec.risk == "high_risk":
                needs_confirm = True
            elif spec.risk == "low_write":
                if not ChatService.is_auto_execute_enabled(user_id, spec.module):
                    needs_confirm = True

            if needs_confirm:
                preview = PantryAgent._build_preview(tool_name, args, user_id)
                pending_queue.append({"tool": tool_name, "arguments": args, "preview": preview})
                PantryAgent._log_action(
                    user_id=user_id,
                    conversation_id=conversation.id,
                    action_name=tool_name,
                    args=args,
                    result={"message": preview},
                    status="pending",
                    confirmation_required=True,
                )
                continue

            try:
                res = spec.handler(user_id, args, conversation=conversation)
                status = "success" if res.get("ok") else "failed"
                PantryAgent._log_action(
                    user_id=user_id,
                    conversation_id=conversation.id,
                    action_name=tool_name,
                    args=args,
                    result=res,
                    status=status,
                    confirmation_required=False,
                )
                executed_results.append({"tool": tool_name, "result": res})
                if res.get("chat_recipe"):
                    latest_chat_recipe = res["chat_recipe"]
                if res.get("recipe_ids"):
                    last_plan_recipe_ids = res["recipe_ids"]
            except Exception as exc:
                err_res = {"ok": False, "error": str(exc)}
                PantryAgent._log_action(
                    user_id=user_id,
                    conversation_id=conversation.id,
                    action_name=tool_name,
                    args=args,
                    result=err_res,
                    status="failed",
                )
                executed_results.append({"tool": tool_name, "result": err_res})

        pending_record = None
        if pending_queue:
            previews = [p["preview"] for p in pending_queue]
            pending_record = PendingAIAction(
                user_id=user_id,
                conversation_id=conversation.id,
                preview_summary=" • ".join(previews),
                status="pending",
                expires_at=utcnow() + timedelta(minutes=30),
            )
            pending_record.action_payload = {"steps": pending_queue}
            db.session.add(pending_record)
            db.session.commit()

        return {
            "executed_results": executed_results,
            "pending_action": pending_record.to_dict() if pending_record else None,
            "chat_recipe": latest_chat_recipe,
            "plan_recipe_ids": last_plan_recipe_ids,
        }

    @staticmethod
    def _build_truthful_reply(exec_bundle: dict, original_message: str) -> str:
        lines = []
        for entry in exec_bundle["executed_results"]:
            tool = entry["tool"]
            res = entry["result"]
            if tool in ("get_pantry_items", "get_user_preferences") and any(
                e["tool"] in ("generate_and_save_chat_recipe", "create_meal_plan")
                for e in exec_bundle["executed_results"]
            ):
                continue
            if tool == "get_pantry_items":
                items = res.get("items", [])
                if not items:
                    lines.append("Pantry Anda saat ini masih kosong.")
                else:
                    sample = ", ".join(f"{i['name']} ({i['quantity']} {i['unit']})" for i in items[:10])
                    lines.append(f"Stok pantry Anda saat ini ({len(items)} bahan): {sample}.")
            elif tool == "get_expiring_ingredients":
                soon = res.get("expiring_soon", [])
                exp = res.get("expired", [])
                low = res.get("low_stock", [])
                lines.append(
                    f"Status bahan: {len(soon)} hampir kedaluwarsa, {len(exp)} sudah kedaluwarsa, dan {len(low)} stok menipis."
                )
            elif tool == "get_dashboard_summary":
                lines.append(
                    f"Ringkasan dapur: {res.get('pantry_total', 0)} bahan di pantry, "
                    f"{res.get('low_stock_count', 0)} hampir habis, "
                    f"{res.get('favorites_count', 0)} favorit, dan "
                    f"{res.get('shopping_pending_count', 0)} item belanja belum dibeli."
                )
            elif tool == "get_shopping_list":
                lines.append(
                    f"Daftar belanja Anda memiliki {res.get('total_count', 0)} item ({res.get('purchased_count', 0)} sudah dibeli)."
                )
            elif tool == "generate_and_save_chat_recipe":
                if res.get("ok"):
                    img_note = (
                        "Foto makanan berhasil dibuat."
                        if res.get("image_status") == "completed"
                        else "Resep berhasil dibuat (foto menggunakan placeholder karena layanan gambar tidak tersedia)."
                    )
                    lines.append(
                        f"Saya telah menyiapkan resep **{res.get('recipe_name')}** untuk {res.get('servings')} porsi, "
                        f"menghitung estimasi biaya total Rp {res.get('total_estimated_cost', 0):,}, "
                        f"dan memeriksa stok pantry Anda. {img_note}"
                    )
                else:
                    lines.append(f"Gagal membuat resep: {res.get('error')}")
            else:
                msg = res.get("message") or res.get("error")
                if msg:
                    lines.append(msg)

        if exec_bundle["pending_action"]:
            lines.append(
                f"Tindakan berikut memerlukan konfirmasi Anda sebelum disimpan: {exec_bundle['pending_action']['preview_summary']}. "
                "Silakan tekan tombol **Konfirmasi** atau **Batal**."
            )

        return "\n\n".join(lines) if lines else f"Permintaan \"{clean_text(original_message, 120)}\" telah diproses."

    @staticmethod
    def run_turn(user_id: int, conversation_id: int, user_message: str, request_id: str | None = None) -> dict:
        conv = ChatService.get_user_conversation(user_id, conversation_id)

        if request_id:
            for existing_msg in reversed(conv.messages):
                if existing_msg.role == "assistant" and existing_msg.metadata_dict.get("request_id") == request_id:
                    return {
                        "conversation": conv.to_dict(),
                        "assistant_message": existing_msg.to_dict(),
                        "chat_recipe": conv.recipes[-1].to_dict() if conv.recipes else None,
                        "pending_action": None,
                        "executed_tools": [],
                        "deduplicated": True,
                    }

        ChatService.append_message(conv, "user", user_message, metadata={"request_id": request_id} if request_id else {})

        planned_steps: list[tuple[str, dict]] = []
        provider, provider_name, _ = get_llm_provider()

        if provider is not None:
            try:
                history_msgs = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}]
                for m in conv.messages[-8:]:
                    if m.role in ("user", "assistant"):
                        history_msgs.append({"role": m.role, "content": m.content[:800]})
                tools_schema = [spec.openai_schema() for spec in TOOL_REGISTRY.values()]
                llm_resp = provider.chat_with_tools(history_msgs, tools=tools_schema)
                for tc in llm_resp.get("tool_calls") or []:
                    tname = tc.get("name")
                    if tname in TOOL_REGISTRY:
                        planned_steps.append((tname, tc.get("arguments") or {}))
            except Exception:
                planned_steps = []

        if not planned_steps:
            planned_steps = PantryAgent._plan_deterministic_steps(user_message, conv)
        elif {t for t, _ in planned_steps}.issubset({"get_pantry_items", "get_user_preferences"}):
            existing_tools = {t for t, _ in planned_steps}
            for tname, targs in PantryAgent._plan_deterministic_steps(user_message, conv):
                if tname not in existing_tools:
                    planned_steps.append((tname, targs))
                    existing_tools.add(tname)

        exec_bundle = PantryAgent._execute_planned_steps(user_id, conv, planned_steps)
        reply_text = PantryAgent._build_truthful_reply(exec_bundle, user_message)

        msg_status = "pending_confirmation" if exec_bundle["pending_action"] else "completed"
        assistant_msg = ChatService.append_message(
            conv,
            "assistant",
            reply_text,
            metadata={
                "request_id": request_id,
                "provider": provider_name,
                "executed_tools": [e["tool"] for e in exec_bundle["executed_results"]],
                "pending_action_id": exec_bundle["pending_action"]["id"] if exec_bundle["pending_action"] else None,
                "chat_recipe_id": exec_bundle["chat_recipe"]["id"] if exec_bundle["chat_recipe"] else None,
            },
            status=msg_status,
        )

        return {
            "conversation": conv.to_dict(),
            "assistant_message": assistant_msg.to_dict(),
            "chat_recipe": exec_bundle["chat_recipe"],
            "pending_action": exec_bundle["pending_action"],
            "executed_tools": [
                {"tool": e["tool"], "ok": e["result"].get("ok", False), "message": e["result"].get("message") or e["result"].get("error")}
                for e in exec_bundle["executed_results"]
            ],
        }

    @staticmethod
    def confirm_pending_action(user_id: int, action_id: int) -> dict:
        pending = PendingAIAction.query.filter_by(id=action_id, user_id=user_id).first()
        if not pending:
            raise LookupError("Permintaan konfirmasi tidak ditemukan.")

        if pending.status != "pending":
            return {"ok": True, "already_processed": True, "status": pending.status, "message": f"Tindakan sudah berstatus '{pending.status}'."}

        if pending.expires_at < utcnow():
            pending.status = "expired"
            db.session.commit()
            return {"ok": False, "status": "expired", "error": "Permintaan konfirmasi telah kedaluwarsa."}

        conv = ChatService.get_user_conversation(user_id, pending.conversation_id)
        steps = pending.action_payload.get("steps") or []
        outcomes = []
        now = utcnow()

        for step in steps:
            tname = step.get("tool")
            args = step.get("arguments") or {}
            spec = TOOL_REGISTRY.get(tname)
            if not spec:
                continue
            try:
                res = spec.handler(user_id, args, conversation=conv)
                status = "success" if res.get("ok") else "failed"
                PantryAgent._log_action(
                    user_id=user_id,
                    conversation_id=conv.id,
                    action_name=tname,
                    args=args,
                    result=res,
                    status=status,
                    confirmation_required=True,
                    confirmed_at=now,
                )
                outcomes.append(res.get("message") or res.get("error") or tname)
            except Exception as exc:
                PantryAgent._log_action(
                    user_id=user_id,
                    conversation_id=conv.id,
                    action_name=tname,
                    args=args,
                    result={"ok": False, "error": str(exc)},
                    status="failed",
                    confirmation_required=True,
                    confirmed_at=now,
                )
                outcomes.append(f"Gagal ({tname}): {exc}")

        pending.status = "confirmed"
        db.session.commit()

        summary_msg = "Tindakan dikonfirmasi & dijalankan:\n" + "\n".join(f"- {o}" for o in outcomes)
        ChatService.append_message(conv, "assistant", summary_msg, metadata={"confirmed_action_id": pending.id})
        return {"ok": True, "status": "confirmed", "message": summary_msg, "outcomes": outcomes}

    @staticmethod
    def cancel_pending_action(user_id: int, action_id: int) -> dict:
        pending = PendingAIAction.query.filter_by(id=action_id, user_id=user_id).first()
        if not pending:
            raise LookupError("Permintaan konfirmasi tidak ditemukan.")
        if pending.status != "pending":
            return {"ok": True, "already_processed": True, "status": pending.status}

        pending.status = "cancelled"
        db.session.commit()

        conv = ChatService.get_user_conversation(user_id, pending.conversation_id)
        for step in pending.action_payload.get("steps") or []:
            PantryAgent._log_action(
                user_id=user_id,
                conversation_id=conv.id,
                action_name=step.get("tool", "unknown"),
                args=step.get("arguments") or {},
                result={"message": "Dibatalkan oleh pengguna"},
                status="cancelled",
                confirmation_required=True,
            )
        ChatService.append_message(conv, "assistant", f"Tindakan dibatalkan: {pending.preview_summary}")
        return {"ok": True, "status": "cancelled", "message": "Tindakan berhasil dibatalkan."}
