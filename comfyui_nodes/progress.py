from comfy_execution.progress import NodeState, get_progress_state


def defer_progress(unique_id):
    entry = get_progress_state().nodes.get(unique_id)
    if entry is not None:
        entry["state"] = NodeState.Pending
