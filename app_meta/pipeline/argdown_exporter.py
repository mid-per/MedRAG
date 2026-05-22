class ArgdownExporter:

    def export(self, question: str, mined: dict, answer: str) -> str:
        conclusion = mined.get("conclusion", f"Answer: {answer}")
        premises = mined.get("premises", [])
        from_internal = mined.get("from_internal_knowledge", False)

        lines = []
        lines.append("# Medical Reasoning Graph")
        lines.append("")

        if from_internal:
            lines.append(f"[Conclusion]: {conclusion}")
            lines.append("")
            lines.append("<Reasoning>: Answer derived from internal medical knowledge without textbook context.")
            lines.append("")
            lines.append("[Conclusion]")
            lines.append(" + <Reasoning>")
            return "\n".join(lines)

        # Source nodes first
        for i, p in enumerate(premises):
            lines.append(f"[Source {i+1}]: {p['source']}")
            lines.append("")

        # Premise nodes
        for i, p in enumerate(premises):
            lines.append(f"<Premise {i+1}>: {p['statement']}")
            lines.append(f" + [Source {i+1}]")
            lines.append("")

        # Conclusion
        lines.append(f"[Conclusion]: {conclusion}")
        for i, p in enumerate(premises):
            lines.append(f" + <Premise {i+1}>")

        return "\n".join(lines)

    def export_json(self, mined: dict, answer: str) -> dict:
        premises = mined.get("premises", [])
        conclusion = mined.get("conclusion", f"Answer: {answer}")
        from_internal = mined.get("from_internal_knowledge", False)

        nodes = []
        edges = []

        nodes.append({
            "id": "conclusion",
            "type": "conclusion",
            "label": conclusion
        })

        if from_internal:
            nodes.append({
                "id": "reasoning",
                "type": "premise",
                "label": "Answered from internal medical knowledge"
            })
            edges.append({
                "from": "reasoning",
                "to": "conclusion",
                "label": "supports"
            })
        else:
            for i, p in enumerate(premises):
                premise_id = f"premise_{i+1}"
                source_id = f"source_{i+1}"

                nodes.append({
                    "id": premise_id,
                    "type": "premise",
                    "label": p["statement"]
                })
                nodes.append({
                    "id": source_id,
                    "type": "source",
                    "label": p["source"]
                })
                edges.append({
                    "from": source_id,
                    "to": premise_id,
                    "label": "supports"
                })
                edges.append({
                    "from": premise_id,
                    "to": "conclusion",
                    "label": "supports"
                })

        return {
            "nodes": nodes,
            "edges": edges,
            "argdown": self.export(None, mined, answer)
        }