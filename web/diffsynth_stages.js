import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const GATE_NODE = "DiffSynthStageGate";
// ComfyUI sizes Markdown from `--comfy-textarea-font-size` (10px by default) and every heading is a
// calc() against it, so re-declaring that one variable rescales titles, lists and code blocks at
// once. The reader view also carries Tailwind `text-sm` at the same specificity as the base rule,
// hence the explicit font-size: without it the body would stay at 14px while the headings grew.
const DOC_FONT_SIZE = 16;
const OPEN_COLOR = "#6b4f00";
const ACCEPTED_COLOR = "#1f4d2b";
const PANEL_WIDTH = 400;
// Cards wrap instead of scrolling sideways. A stage with nine takes used to hide seven of them
// behind a scrollbar that the fixed panel height clipped away, and the column layout leaves no room
// to widen the node. Three cards fit the panel with room to spare for the widget's own padding, so
// every candidate stays visible and the node only grows by rows.
const CARD_WIDTH = 120;
const CARDS_PER_ROW = 3;
const CARD_GAP = 6;
const WIDGET_MARGIN = 10;
const BAR_HEIGHT = 26;
// An inference node takes its inputs from the pipeline signature, so a prompt arrives as a multiline
// STRING widget with no height of its own and ComfyUI falls back to its default one. Measuring the
// text lets a one-line prompt stay compact while a long one grows, but only as far as a person can
// still read it in one look.
const PROMPT_MIN_HEIGHT = 60;
const PROMPT_MAX_HEIGHT = 200;
const INFERENCE_NODE = /^DiffSynth.*Inference$/;
const PREVIEW_HEIGHT = { IMAGE: 71, AUDIO: 40 };
const CARD_CHROME = 58;
const NOTE_HEIGHT = 26;
const CONTAINER_PADDING = 8;

if (!document.getElementById("diffsynth-doc-style")) {
    const style = document.createElement("style");
    style.id = "diffsynth-doc-style";
    style.textContent = `.comfy-markdown-content {
        --comfy-textarea-font-size: ${DOC_FONT_SIZE}px;
        font-size: var(--comfy-textarea-font-size);
    }`;
    document.head.appendChild(style);
}

function widget(node, name) {
    return (node.widgets || []).find((w) => w.name === name);
}

function widgetValue(node, name, fallback) {
    const found = widget(node, name);
    return found === undefined || found.value === undefined ? fallback : found.value;
}

// A scratch textarea answers what the text wants; the real one only reports the height it is
// currently allowed to occupy. It has to be in the document for scrollHeight to mean anything, and
// visibility:hidden still gives it a layout box.
const promptProbe = document.createElement("textarea");
promptProbe.setAttribute("readonly", "");
promptProbe.style.cssText = "position:fixed;left:-9999px;top:0;visibility:hidden;"
    + "box-sizing:border-box;white-space:pre-wrap;word-break:break-word;overflow:hidden;";
document.body?.appendChild(promptProbe);

function promptHeight(element, width) {
    const style = getComputedStyle(element);
    const fontSize = parseFloat(style.fontSize) || 10;
    const line = parseFloat(style.lineHeight) || fontSize * 1.4;
    const padding = (parseFloat(style.paddingLeft) || 0) + (parseFloat(style.paddingRight) || 0);
    promptProbe.style.fontFamily = style.fontFamily;
    promptProbe.style.fontSize = `${fontSize}px`;
    promptProbe.style.lineHeight = `${line}px`;
    promptProbe.style.padding = style.padding;
    promptProbe.style.width = `${Math.max(40, width - padding)}px`;
    promptProbe.value = element.value || "";
    // Not every textarea has a box yet when a workflow is still loading; fall back to counting lines.
    const measured = promptProbe.scrollHeight;
    const wanted = measured > 0 ? measured : (promptProbe.value.split("\n").length + 1) * line;
    return Math.min(PROMPT_MAX_HEIGHT, Math.max(PROMPT_MIN_HEIGHT, wanted + 4));
}

function fitNode(node) {
    if (!node.graph) return;
    node.arrange?.();
    const fitted = node.computeSize();
    // Rounding leaves a pixel or two of drift between passes; only move when it is visible.
    if (Math.abs(node.size[1] - fitted[1]) > 2) node.setSize([node.size[0], fitted[1]]);
}

// Multiline STRING inputs (prompt, negative_prompt, lyrics) are DOM widgets whose element is the
// textarea itself. The height is pinned through the widget's own getHeight option: styling the element
// directly is overwritten by the layout on its next pass.
function sizePromptBoxes(node) {
    for (const input of node.widgets || []) {
        if (input.element?.tagName !== "TEXTAREA") continue;
        input.options = {
            ...(input.options || {}),
            getHeight: () => promptHeight(input.element, node.size[0] - WIDGET_MARGIN * 2),
        };
    }
}

function applyPromptSizing(node, tries = 5) {
    sizePromptBoxes(node);
    fitNode(node);
    const pending = (node.widgets || []).some(
        (input) => input.element?.tagName === "TEXTAREA" && !input.element.isConnected);
    // The canvas mounts a node's widgets a frame or two after a workflow configures it. Measuring
    // before that sizes every prompt from the fallback, which leaves a saved box too short.
    if (pending && tries > 0) setTimeout(() => applyPromptSizing(node, tries - 1), 100);
}

function wirePromptSizing(nodeType) {
    // A type can be registered again when the extension reloads; wrapping twice would attach a second
    // set of listeners and every keystroke would then resize the node twice.
    if (nodeType.prototype.diffsynthPromptSizing) return;
    nodeType.prototype.diffsynthPromptSizing = true;

    const onNodeCreated = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
        onNodeCreated?.apply(this, arguments);
        const node = this;
        // One frame later the textarea has its font and its width, which is what the measurement needs.
        requestAnimationFrame(() => applyPromptSizing(node));
        for (const input of node.widgets || []) {
            if (input.element?.tagName === "TEXTAREA") {
                input.element.addEventListener("input", () => fitNode(node));
            }
        }
    };

    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
        onConfigure?.apply(this, arguments);
        const node = this;
        // A saved workflow restores its own node size after the widgets are built; without this pass
        // the box keeps the height it had when that workflow was saved.
        requestAnimationFrame(() => applyPromptSizing(node));
    };

    const onResize = nodeType.prototype.onResize;
    nodeType.prototype.onResize = function (size) {
        onResize?.apply(this, arguments);
        const node = this;
        // Only a width change rewraps the text; a height change is the user dragging the node and is
        // left alone, otherwise the node would snap back while the handle is still held.
        if (size && size[0] === node.diffsynthPromptWidth) return;
        node.diffsynthPromptWidth = size?.[0];
        requestAnimationFrame(() => fitNode(node));
    };
}

// /view answers with an ETag but no Cache-Control, so a page left open keeps the decoded image for
// that URL. Numbering restarts at take_0001 after "Clear all takes", which means a brand new take
// can reuse a deleted take's filename and the card would still show the old picture. The take's
// creation time versions the URL, so a rewritten file is always fetched again.
function viewUrl(subfolder, filename, version) {
    const query = new URLSearchParams({ filename, subfolder: subfolder || "", type: "output" });
    if (version) query.set("v", String(Math.round(Number(version) * 1000)));
    return api.apiURL(`/view?${query.toString()}`);
}

function toast(severity, summary, detail) {
    app.extensionManager?.toast?.add({ severity, summary, detail, life: 8000 });
}

async function fetchStage(stage) {
    const response = await api.fetchApi(`/diffsynth_stages/${encodeURIComponent(stage)}`);
    if (!response.ok) {
        // A 404 here means the route never registered; say so instead of rendering "0 takes" and
        // making the panel look like the stage is simply empty.
        console.warn(`[DiffSynth] stage "${stage}" lookup failed: HTTP ${response.status}`);
        return { takes: [], accepted: null, error: response.status };
    }
    return await response.json();
}

async function postStage(stage, action, body) {
    const response = await api.fetchApi(`/diffsynth_stages/${encodeURIComponent(stage)}/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
    });
    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        toast("error", "DiffSynth stage", detail.error || response.statusText);
        return false;
    }
    return true;
}

function cardHeight(take) {
    const preview = PREVIEW_HEIGHT[take.kind] ?? PREVIEW_HEIGHT.IMAGE;
    const audio = take.audio ? PREVIEW_HEIGHT.AUDIO + 4 : 0;
    return CARD_CHROME + preview + audio + (take.note ? NOTE_HEIGHT : 0);
}

function panelHeight(takes) {
    if (!takes.length) return BAR_HEIGHT + CONTAINER_PADDING;
    const heights = takes.map(cardHeight);
    const rows = Math.ceil(takes.length / CARDS_PER_ROW);
    let cards = 0;
    for (let row = 0; row < rows; row += 1) {
        // Rows can differ in height: a take with a note or a sound track is taller than a plain still.
        cards += Math.max(...heights.slice(row * CARDS_PER_ROW, (row + 1) * CARDS_PER_ROW));
    }
    return BAR_HEIGHT + 4 + cards + (rows - 1) * CARD_GAP + CONTAINER_PADDING;
}

function requestHeight(node, height) {
    const total = height + WIDGET_MARGIN * 2;
    const takesWidget = widget(node, "takes");
    if (!takesWidget) return;
    takesWidget.computeLayoutSize = () => ({ minHeight: total, maxHeight: total, minWidth: 0 });
    if (!node.graph) return;
    node.arrange?.();
    const fitted = node.computeSize();
    // Grow as well as shrink: extra takes add rows, and keeping a stale height would clip them.
    if (Math.abs(node.size[1] - fitted[1]) > 2) node.setSize([node.size[0], fitted[1]]);
    node.graph.setDirtyCanvas(true, true);
}

function mediaElement(kind, subfolder, filename, version) {
    const url = viewUrl(subfolder, filename, version);
    if (kind === "AUDIO") {
        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = url;
        audio.style.cssText = `width:${CARD_WIDTH - 10}px;height:${PREVIEW_HEIGHT.AUDIO}px;`;
        return audio;
    }
    const isVideo = filename.endsWith(".mp4");
    const element = document.createElement(isVideo ? "video" : "img");
    element.src = url;
    if (isVideo) {
        // A clip take carries its own sound track, so the player stays audible; nothing autoplays,
        // so several cards side by side never talk over each other.
        element.controls = true;
        element.loop = true;
    }
    element.style.cssText = `width:${CARD_WIDTH - 10}px;height:${PREVIEW_HEIGHT.IMAGE}px;`
        + "object-fit:contain;background:#111;border-radius:4px;";
    return element;
}

function takeCard(node, stage, take, subfolder, accepted, selectable) {
    const card = document.createElement("div");
    card.style.cssText = `display:flex;flex-direction:column;gap:3px;padding:4px;border-radius:6px;`
        + `border:1px solid ${accepted ? "#4caf50" : "#3a3a3a"};background:#1b1b1b;`
        + `width:${CARD_WIDTH}px;flex:0 0 auto;`;

    const header = document.createElement("div");
    header.style.cssText = "display:flex;justify-content:space-between;font-size:10px;color:#ccc;height:14px;";
    const label = document.createElement("span");
    label.textContent = `#${take.index}`;
    header.appendChild(label);
    const created = document.createElement("span");
    created.textContent = new Date(take.created * 1000).toLocaleTimeString();
    header.appendChild(created);
    card.appendChild(header);

    const previews = take.previews || [];
    const preview = previews.find((name) => name.endsWith(".mp4")) || previews[previews.length - 1];
    card.appendChild(preview
        ? mediaElement(take.kind, subfolder, preview, take.created)
        : document.createElement("div"));
    if (take.audio) card.appendChild(mediaElement("AUDIO", subfolder, take.audio, take.created));

    if (take.note) {
        const note = document.createElement("div");
        note.textContent = take.note;
        note.title = take.note;
        note.style.cssText = `font-size:10px;color:#999;height:${NOTE_HEIGHT - 4}px;overflow:hidden;`;
        card.appendChild(note);
    }

    const button = document.createElement("button");
    button.textContent = accepted ? "Accepted" : "Accept & continue";
    button.disabled = accepted || !selectable;
    button.style.cssText = "font-size:10px;height:22px;padding:0 4px;cursor:pointer;overflow:hidden;";
    button.addEventListener("click", async () => {
        if (await postStage(stage, "accept", { take: take.index, downstream: downstreamStages(node) })) {
            await node.diffsynthRefresh();
        }
    });
    card.appendChild(button);
    return card;
}

function gatesOf() {
    const graph = app.rootGraph || app.graph;
    const flattened = (graph?.computeExecutionOrder(false) || [])
        .filter((item) => item.mode !== LiteGraph.NEVER && item.mode !== LiteGraph.BYPASS)
        .flatMap((item) => item.isSubgraphNode?.()
            ? item.getInnerNodes(new Map())
            : [{ id: String(item.id), node: item }]);
    const gates = {};
    for (const { id, node } of flattened) {
        if (node.comfyClass === GATE_NODE && node.diffsynthPanel
            && node.mode !== LiteGraph.NEVER && node.mode !== LiteGraph.BYPASS) gates[id] = node;
    }
    return Object.values(gates);
}

function downstreamStages(node) {
    const gates = gatesOf();
    return gates.slice(gates.indexOf(node) + 1).map((gate) => widgetValue(gate, "stage", "stage_1"));
}

function recordingGate(gates) {
    return gates.find((gate) => !gate.diffsynthAccepted) || null;
}

async function refreshGates(node) {
    const gates = gatesOf();
    if (node?.diffsynthPanel && !gates.includes(node)) gates.push(node);
    await Promise.all(gates.map(async (gate) => {
        gate.diffsynthManifest = await fetchStage(widgetValue(gate, "stage", "stage_1"));
        gate.diffsynthAccepted = gate.diffsynthManifest.accepted;
    }));
    const recording = recordingGate(gates);
    for (const gate of gates) render(gate, gate.diffsynthPanel, gate.diffsynthManifest, recording);
}

function render(node, container, manifest, recording) {
    container.replaceChildren();
    const stage = widgetValue(node, "stage", "stage_1");
    const takes = manifest.takes || [];
    const accepted = manifest.accepted;

    const bar = document.createElement("div");
    bar.style.cssText = `display:flex;gap:6px;align-items:center;font-size:11px;color:#ddd;`
        + `height:${BAR_HEIGHT}px;overflow:hidden;`;
    const state = document.createElement("span");
    state.textContent = accepted ? `accepted #${accepted}` : (recording === node ? "BREAKPOINT" : "waiting");
    state.style.cssText = `flex:0 0 auto;font-weight:600;`
        + `color:${accepted ? "#7ecf8f" : (recording === node ? "#f0c674" : "#9aa0a6")};`;
    bar.appendChild(state);

    const detail = accepted
        ? ""
        : (recording === node
            ? `next run records take #${takes.length + 1}`
            : `waiting for ${recording ? widgetValue(recording, "stage", "?") : "an accepted take"}`);
    const info = document.createElement("span");
    info.textContent = `${takes.length} take${takes.length === 1 ? "" : "s"}`
        + (detail ? ` · ${detail}` : "");
    info.title = info.textContent;
    info.style.cssText = "flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
    bar.appendChild(info);

    if (accepted || recording === node) {
        const action = document.createElement("button");
        action.style.cssText = "flex:0 0 auto;font-size:11px;padding:2px 8px;cursor:pointer;";
        if (accepted) {
            action.textContent = "Reopen stage";
            action.title = "Deselect the accepted take: the stage turns amber again and runs next.";
            action.addEventListener("click", async () => {
                if (await postStage(stage, "reopen", { downstream: downstreamStages(node) })) {
                    await node.diffsynthRefresh();
                }
            });
        } else {
            action.textContent = "New take";
            action.title = "Queue the workflow: this stage records the next take.";
            action.addEventListener("click", () => app.queuePrompt(0, 1));
        }
        bar.appendChild(action);
    }
    if (takes.length) {
        const clear = document.createElement("button");
        clear.style.cssText = "flex:0 0 auto;font-size:11px;padding:2px 8px;cursor:pointer;color:#e2a0a0;";
        clear.textContent = "Clear all takes";
        clear.title = `Delete every take of ${stage} from output/diffsynth_stages/${stage}/.`;
        clear.addEventListener("click", async () => {
            const warned = window.confirm(`Delete all ${takes.length} takes of ${stage}? `
                + "Downstream takes are kept, but their selections will be cleared.");
            if (warned && await postStage(stage, "clear", { downstream: downstreamStages(node) })) {
                await node.diffsynthRefresh();
            }
        });
        bar.appendChild(clear);
    }
    container.appendChild(bar);

    if (takes.length) {
        const strip = document.createElement("div");
        strip.style.cssText = `display:flex;flex-wrap:wrap;align-content:flex-start;gap:${CARD_GAP}px;margin-top:4px;`;
        for (const take of takes) {
            strip.appendChild(takeCard(node, stage, take, manifest.subfolder, take.index === accepted,
                !!accepted || recording === node));
        }
        container.appendChild(strip);
    }

    requestHeight(node, panelHeight(takes));
    node.bgcolor = accepted ? ACCEPTED_COLOR : (recording === node ? OPEN_COLOR : null);
    if (node.size && node.size[0] < PANEL_WIDTH) node.setSize([PANEL_WIDTH, node.size[1]]);
}

app.registerExtension({
    name: "DiffSynth.StageGate",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (INFERENCE_NODE.test(nodeData.name)) {
            wirePromptSizing(nodeType);
            return;
        }
        if (nodeData.name !== GATE_NODE) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            onNodeCreated?.apply(this, arguments);
            const node = this;
            const container = document.createElement("div");
            container.style.cssText = "padding:4px;overflow:auto;";
            const takesWidget = node.addDOMWidget("takes", "div", container, { hideOnZoom: false });
            takesWidget.serialize = false;
            takesWidget.options.serialize = false;
            requestHeight(node, BAR_HEIGHT + CONTAINER_PADDING);
            node.diffsynthPanel = container;
            node.diffsynthAccepted = null;
            node.diffsynthRefresh = () => refreshGates(node);
            node.diffsynthRefresh();

            const onWidgetChanged = nodeType.prototype.onWidgetChanged;
            node.onWidgetChanged = function (name, value, ...rest) {
                onWidgetChanged?.apply(this, [name, value, ...rest]);
                if (name === "stage") node.diffsynthRefresh();
            };
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            onExecuted?.apply(this, arguments);
            this.diffsynthRefresh?.();
        };
    },

    setup() {
        const events = ["diffsynth_stage_take", "diffsynth_stage_accepted", "diffsynth_stage_reopened",
            "diffsynth_stage_cleared"];
        for (const event of events) {
            api.addEventListener(event, () => refreshGates());
        }
        api.addEventListener("diffsynth_stage_breakpoint", (event) => {
            const detail = event.detail;
            toast("warn", `Breakpoint: ${detail.stage}`, `Take ${detail.take} recorded. Accept a take to release the next stage.`);
            refreshGates();
        });
    },
});
