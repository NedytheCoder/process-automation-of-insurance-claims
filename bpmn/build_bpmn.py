# This is for building the As-is and the To-be models to BPMN XML and SVG
import html
from pathlib import Path
from xml.sax.saxutils import escape
import model as m
from model import event_r, gw  # geometry constants live at module scope in model.py

here = Path(__file__).resolve().parent
lane_header_width = 34
pool_header_width = 30
left = pool_header_width + lane_header_width

bpmn_tag = {
    "startEvent": "startEvent",
    "endEvent": "endEvent",
    "task": "task",
    "userTask": "userTask",
    "manualTask": "manualTask",
    "serviceTask": "serviceTask",
    "xor": "exclusiveGateway",
    "and": "parallelGateway",
}

fill = {
    "task": "#ffffff",
    "userTask": "#ffffff",
    "manualTask": "#ffffff",
    "serviceTask": "#dbeafe",
}

lane_tint = ["#f8fafc", "#f1f5f9"]

# The function for turning a flow into a polyline of points
def waypoints(m, flow):
    a, b = m.node(flow.src), m.node(flow.dst)
    if flow.route == "h" and abs(a.cy - b.cy) < 6:
        return [(a.x + a.w, a.cy), (b.x, b.cy)]
    if flow.route == "vh":
        mid_y = b.cy
        return [(a.cx, a.y + a.h if b.cy > a.cy else a.y), (a.cx, mid_y), (b.x, mid_y)]
    if flow.route == "hv":
        mid_x = b.cx
        return [(a.x + a.w, a.cy), (mid_x, a.cy), (mid_x, b.y if b.cy > a.cy else b.y + b.h)]
    if flow.route == "loop":
        drop = a.y + a.h + 34
        return [(a.cx, a.y + a.h), (a.cx, drop), (b.cx, drop), (b.cx, b.y)]
    return [(a.x + a.w, a.cy), ((a.x + a.w + b.x) / 2, a.cy), ((a.x + a.w + b.x) / 2, b.cy), (b.x, b.cy)]

def to_xml(m):
    proc_id = m.id
    lines = []
    add = lines.append
    add('<?xml version="1.0" encoding="UTF-8"?>')
    add('<bpmn:definitions '
        'xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
        'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        f'id="Definitions_{proc_id}" targetNamespace="http://shannonmutual.ie/bpmn">')

    add(f'  <bpmn:collaboration id="Collab_{proc_id}">')
    add(f'    <bpmn:participant id="Pool_{proc_id}" '
        f'name="Shannon Mutual Insurance" processRef="{proc_id}" />')
    add('  </bpmn:collaboration>')

    add(f'  <bpmn:process id="{proc_id}" name="{escape(m.name)}" isExecutable="false">')

    # Lanes
    add(f'    <bpmn:laneSet id="LaneSet_{proc_id}">')
    for lane in m.lanes:
        add(f'      <bpmn:lane id="{lane.id}" name="{escape(lane.name)}">')
        for node in m.nodes:
            if node.lane == lane.id:
                add(f'        <bpmn:flowNodeRef>{node.id}</bpmn:flowNodeRef>')
        add('      </bpmn:lane>')
    add('    </bpmn:laneSet>')

    # Flow nodes
    for node in m.nodes:
        tag = bpmn_tag[node.kind]
        name = escape(node.label.replace("\n", " "))
        incoming = [f.src for f in m.flows if f.dst == node.id]
        outgoing = [f.dst for f in m.flows if f.src == node.id]
        add(f'    <bpmn:{tag} id="{node.id}" name="{name}">')
        for i, src in enumerate(incoming):
            add(f'      <bpmn:incoming>Flow_{src}_{node.id}</bpmn:incoming>')
        for i, dst in enumerate(outgoing):
            add(f'      <bpmn:outgoing>Flow_{node.id}_{dst}</bpmn:outgoing>')
        if node.marker == "message" and node.kind == "startEvent":
            add(f'      <bpmn:messageEventDefinition id="msgDef_{node.id}" />')
        add(f'    </bpmn:{tag}>')

    # Sequence flows
    for f in m.flows:
        fid = f"Flow_{f.src}_{f.dst}"
        nm = f' name="{escape(f.label)}"' if f.label else ""
        add(f'    <bpmn:sequenceFlow id="{fid}"{nm} '
            f'sourceRef="{f.src}" targetRef="{f.dst}" />')
    add('  </bpmn:process>')

    add('  <bpmndi:BPMNDiagram id="Diagram_1">')
    add(f'    <bpmndi:BPMNPlane id="Plane_1" bpmnElement="Collab_{proc_id}">')

    add(f'      <bpmndi:BPMNShape id="Shape_Pool" bpmnElement="Pool_{proc_id}" '
        f'isHorizontal="true">')
    add(f'        <dc:Bounds x="40" y="40" width="{m.width + left}" '
        f'height="{m.height}" />')
    add('      </bpmndi:BPMNShape>')

    for lane in m.lanes:
        add(f'      <bpmndi:BPMNShape id="Shape_{lane.id}" '
            f'bpmnElement="{lane.id}" isHorizontal="true">')
        add(f'        <dc:Bounds x="{40 + pool_header_width}" y="{40 + lane.y}" '
            f'width="{m.width + lane_header_width}" height="{lane.h}" />')
        add('      </bpmndi:BPMNShape>')

    for node in m.nodes:
        add(f'      <bpmndi:BPMNShape id="Shape_{node.id}" bpmnElement="{node.id}">')
        add(f'        <dc:Bounds x="{40 + left + node.x}" y="{40 + node.y}" '
            f'width="{node.w}" height="{node.h}" />')
        add('      </bpmndi:BPMNShape>')

    for f in m.flows:
        fid = f"Flow_{f.src}_{f.dst}"
        add(f'      <bpmndi:BPMNEdge id="Edge_{fid}" bpmnElement="{fid}">')
        for (x, y) in waypoints(m, f):
            add(f'        <di:waypoint x="{40 + left + x:.0f}" y="{40 + y:.0f}" />')
        add('      </bpmndi:BPMNEdge>')

    add('    </bpmndi:BPMNPlane>')
    add('  </bpmndi:BPMNDiagram>')
    add('</bpmn:definitions>')
    return "\n".join(lines)


def wrap(text):
    return text.split("\n")

def to_svg(m):
    W = m.width + left + 80
    H = m.height + 80
    s = []
    add = s.append

    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Arial, sans-serif">')
    add('<defs>'
        '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        '<path d="m 0 0 L 10 5 L 0 10 z" fill="#334155"/></marker></defs>')
    add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

    ox, oy = 30, 30  # canvas origin

    # Pool + lanes
    add(f'<rect x="{ox}" y="{oy}" width="{m.width + left}" height="{m.height}" '
        f'fill="none" stroke="#334155" stroke-width="2"/>')
    add(f'<rect x="{ox}" y="{oy}" width="{pool_header_width}" height="{m.height}" '
        f'fill="#e2e8f0" stroke="#334155" stroke-width="2"/>')
    add(f'<text x="{ox + pool_header_width/2}" y="{oy + m.height/2}" '
        f'transform="rotate(-90 {ox + pool_header_width/2} {oy + m.height/2})" '
        f'text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">'
        f'Shannon Mutual Insurance</text>')

    for i, lane in enumerate(m.lanes):
        ly = oy + lane.y
        add(f'<rect x="{ox + pool_header_width}" y="{ly}" '
            f'width="{m.width + lane_header_width}" height="{lane.h}" '
            f'fill="{lane_tint[i % 2]}" stroke="#94a3b8" stroke-width="1"/>')
        add(f'<rect x="{ox + pool_header_width}" y="{ly}" width="{lane_header_width}" '
            f'height="{lane.h}" fill="#f1f5f9" stroke="#94a3b8"/>')
        cxl = ox + pool_header_width + lane_header_width / 2
        add(f'<text x="{cxl}" y="{ly + lane.h/2}" '
            f'transform="rotate(-90 {cxl} {ly + lane.h/2})" text-anchor="middle" '
            f'font-size="11.5" font-weight="600" fill="#0f172a">'
            f'{html.escape(lane.name)}</text>')

    gx, gy = ox + left, oy  # element origin

    # Flows go first so that shapes sit on top
    for f in m.flows:
        pts = waypoints(m, f)
        path = " ".join(f"{gx + x:.1f},{gy + y:.1f}" for (x, y) in pts)
        add(f'<polyline points="{path}" fill="none" stroke="#334155" '
            f'stroke-width="1.6" marker-end="url(#arrow)"/>')
        if f.label:
            lx, ly = pts[0][0], pts[0][1]
            if len(pts) > 1:
                lx = (pts[0][0] + pts[1][0]) / 2
                ly = (pts[0][1] + pts[1][1]) / 2
            add(f'<rect x="{gx + lx - 3 - len(f.label)*3.1}" y="{gy + ly - 17}" '
                f'width="{len(f.label)*6.2 + 6}" height="14" fill="#ffffff" '
                f'opacity="0.95"/>')
            add(f'<text x="{gx + lx}" y="{gy + ly - 6}" text-anchor="middle" '
                f'font-size="10.5" fill="#475569">{html.escape(f.label)}</text>')

    # Shapes
    for n in m.nodes:
        x, y = gx + n.x, gy + n.y
        if n.kind in ("startEvent", "endEvent"):
            sw = 1.8 if n.kind == "startEvent" else 3.4
            add(f'<circle cx="{x + event_r}" cy="{y + event_r}" '
                f'r="{event_r}" fill="#ffffff" stroke="#334155" '
                f'stroke-width="{sw}"/>')
            if n.marker == "message":
                add(f'<rect x="{x + 10}" y="{y + 14}" width="20" height="13" '
                    f'fill="none" stroke="#334155" stroke-width="1.2"/>')
                add(f'<polyline points="{x+10},{y+14} {x+20},{y+22} {x+30},{y+14}" '
                    f'fill="none" stroke="#334155" stroke-width="1.2"/>')
            for j, line in enumerate(wrap(n.label)):
                add(f'<text x="{x + event_r}" y="{y + n.h + 13 + j*12}" '
                    f'text-anchor="middle" font-size="10.5" fill="#0f172a">'
                    f'{html.escape(line)}</text>')

        elif n.kind in ("xor", "and"):
            c = gw / 2
            add(f'<polygon points="{x+c},{y} {x+gw},{y+c} {x+c},{y+gw} {x},{y+c}" '
                f'fill="#fef9c3" stroke="#334155" stroke-width="1.8"/>')
            sym = "&#215;" if n.kind == "xor" else "+"
            add(f'<text x="{x+c}" y="{y+c+6}" text-anchor="middle" font-size="17" '
                f'fill="#334155">{sym}</text>')
            glines = wrap(n.label)
            # Stack multi-line gateway labels fully above the diamond.
            gtop = y - 8 - (len(glines) - 1) * 12
            for j, line in enumerate(glines):
                add(f'<text x="{x+c}" y="{gtop + j*12}" text-anchor="middle" '
                    f'font-size="10.5" font-weight="600" fill="#0f172a">'
                    f'{html.escape(line)}</text>')

        else:
            node_fill = fill.get(n.kind, "#ffffff")
            add(f'<rect x="{x}" y="{y}" width="{n.w}" height="{n.h}" rx="9" '
                f'fill="{node_fill}" stroke="#334155" stroke-width="1.6"/>')
            # task-type marker, top-left
            mk = {"userTask": "&#128100;", "manualTask": "&#9997;",
                  "serviceTask": "&#9881;"}.get(n.kind)
            if mk:
                add(f'<text x="{x + 8}" y="{y + 16}" font-size="11" '
                    f'fill="#475569">{mk}</text>')
            lines_ = wrap(n.label)
            start_y = y + n.h / 2 - (len(lines_) - 1) * 7 + 4
            for j, line in enumerate(lines_):
                add(f'<text x="{x + n.w/2}" y="{start_y + j*14}" '
                    f'text-anchor="middle" font-size="11.5" fill="#0f172a">'
                    f'{html.escape(line)}</text>')

    for (ax, ay, text) in m.annotations:
        add(f'<text x="{gx + ax}" y="{gy + ay}" font-size="10.5" '
            f'font-style="italic" fill="#64748b">{html.escape(text)}</text>')

    add('</svg>')
    return "\n".join(s)


def main():
    for builder, stem in ((m.as_is, "as_is"), (m.to_be, "to_be")):
        spec = builder()
        (here / f"{stem}.bpmn").write_text(to_xml(spec), encoding="utf-8")
        (here / f"{stem}.svg").write_text(to_svg(spec), encoding="utf-8")
        print(f"{stem}: {len(spec.nodes)} flow nodes, {len(spec.flows)} sequence flows, "
              f"{len(spec.lanes)} lanes  ->  {stem}.bpmn, {stem}.svg")


if __name__ == "__main__":
    main()
