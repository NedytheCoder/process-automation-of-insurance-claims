# The is the single source of truth for the 2 bpmn models so neither of them ever mean different things at any point in time

from dataclasses import dataclass, field

# Geometry constants shared by the XML and the SVG renderer.
task_width, task_height = 150, 74
event_r = 20
gw = 44

@dataclass
class Node:
    id: str
    kind: str
    label: str
    x: int
    y: int
    lane: str
    marker: str = ""

    @property
    def w(self):
        if self.kind in ("startEvent", "endEvent"):
            return event_r * 2
        if self.kind in ("xor", "and"):
            return gw
        return task_width

    @property
    def h(self):
        if self.kind in ("startEvent", "endEvent"):
            return event_r * 2
        if self.kind in ("xor", "and"):
            return gw
        return task_height

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

@dataclass
class Flow:
    src: str
    dst: str
    label: str = ""
    route: str = "h"

@dataclass
class Lane:
    id: str
    name: str
    y: int
    h: int

@dataclass
class Model:
    id: str
    name: str
    lanes: list[Lane]
    nodes: list[Node]
    flows: list[Flow]
    width: int
    annotations: list[tuple[int, int, str]] = field(default_factory=list)

    def node(self, node_id):
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)

    @property
    def height(self):
        return sum(l.h for l in self.lanes)

# This is the fully manual motor claim intake and triage
def as_is():
    lanes = [
        Lane("lane_admin", "Claims Administration", 0, 260),
        Lane("lane_handling", "Claims Handling", 260, 290),
        Lane("lane_finance", "Finance", 550, 150),
    ]
    r1, r2, r3 = 120, 370, 590

    n = [
        Node("s1", "startEvent", "FNOL received\nfrom broker", 60, r1 + 17, "lane_admin", "message"),
        Node("t1", "manualTask", "Open and read\nFNOL attachment", 130, r1, "lane_admin"),
        Node("t2", "userTask", "Look up policy on\npolicy system", 320, r1, "lane_admin"),
        Node("t3", "userTask", "Check eligibility\nagainst policy terms", 510, r1, "lane_admin"),
        Node("g1", "xor", "Eligible?", 720, r1 + 15, "lane_admin"),
        Node("t4", "userTask", "Draft and send\nquery letter", 810, r1 - 95, "lane_admin"),
        Node("e1", "endEvent", "Claim not\nopened", 1030, r1 - 78, "lane_admin"),
        Node("t5", "userTask", "Key claim into\nClaimsPortal", 830, r1, "lane_admin"),
        Node("t6", "manualTask", "Read narrative and\njudge severity", 130, r2, "lane_handling"),
        Node("t7", "userTask", "Retrieve claimant\nclaim history", 320, r2, "lane_handling"),
        Node("t8", "manualTask", "Complete counter-\nfraud checklist", 510, r2, "lane_handling"),
        Node("g2", "xor", "Triage\noutcome?", 720, r2 + 15, "lane_handling"),
        Node("t9", "userTask", "Assign to senior\nadjuster", 830, r2 - 95, "lane_handling"),
        Node("t10", "userTask", "Assign to claims\nhandler", 830, r2, "lane_handling"),
        Node("t11", "userTask", "Refer to Special\nInvestigations", 830, r2 + 95, "lane_handling"),
        Node("t12", "userTask", "Issue settlement\npayment", 830, r3, "lane_finance"),
        Node("e2", "endEvent", "Claim\nconcluded", 1090, r3 + 17, "lane_finance"),
    ]

    f = [
        Flow("s1", "t1"), Flow("t1", "t2"), Flow("t2", "t3"), Flow("t3", "g1"),
        Flow("g1", "t4", "no", "vh"), Flow("t4", "e1"),
        Flow("g1", "t5", "yes"),
        Flow("t5", "t6", "", "loop"),
        Flow("t6", "t7"), Flow("t7", "t8"), Flow("t8", "g2"),
        Flow("g2", "t9", "complex", "vh"),
        Flow("g2", "t10", "standard"),
        Flow("g2", "t11", "suspected fraud", "vh"),
        Flow("g2", "t12", "fast track", "vh"),
        Flow("t9", "e2", "", "hv"), Flow("t10", "e2", "", "hv"),
        Flow("t11", "e2", "", "hv"), Flow("t12", "e2"),
    ]

    return Model("Process_AsIs", "Motor claim handling (As-Is)", lanes, n, f, width=1240, annotations=[(60, 715, "Every task in this process is performed by a person. Average end-to-end cycle time: 5.2 working days.")])

# This is the to-be, for the rpa intake + agentic triage while keeping humans retained for judgement
def to_be():
    lanes = [
        Lane("lane_bot", "FNOL Intake Bot  (Solution A - RPA)", 0, 250),
        Lane("lane_agent", "Triage Agent  (Solution B - agentic)", 250, 200),
        Lane("lane_handling", "Claims Handling  (human)", 450, 310),
        Lane("lane_finance", "Finance", 760, 150),
    ]
    r1, r2, r3, r4 = 120, 313, 580, 800

    n = [
        Node("s1", "startEvent", "FNOL submission\nreceived", 60, r1 + 17, "lane_bot", "message"),
        Node("a1", "serviceTask", "Extract fields from\nsubmission", 130, r1, "lane_bot"),
        Node("a2", "serviceTask", "Apply 8 eligibility\nrules (R1-R8)", 320, r1, "lane_bot"),
        Node("g1", "xor", "All rules\npass?", 530, r1 + 15, "lane_bot"),
        Node("a3", "serviceTask", "Draft query letter\nand queue exception", 620, r1 - 98, "lane_bot"),
        Node("e1", "endEvent", "Referred to\nclaimant", 850, r1 - 81, "lane_bot"),
        Node("a4", "serviceTask", "Register claim via\nClaimsPortal UI", 620, r1, "lane_bot"),
        Node("b1", "serviceTask", "Gather policy, history\nand fraud indicators", 130, r2, "lane_agent"),
        Node("b2", "serviceTask", "Assess narrative and\ndecide triage band", 340, r2, "lane_agent"),
        Node("b3", "serviceTask", "Record decision and\nrationale", 550, r2, "lane_agent"),
        Node("g2", "xor", "Band?", 760, r2 + 15, "lane_agent"),
        Node("c1", "userTask", "Senior adjuster\nreviews", 850, r3 - 96, "lane_handling"),
        Node("c2", "userTask", "Handler works\nclaim", 850, r3, "lane_handling"),
        Node("c3", "userTask", "SIU investigates", 850, r3 + 96, "lane_handling"),
        Node("d1", "serviceTask", "Auto-settle within\nauthority limit", 850, r4, "lane_finance"),
        Node("e2", "endEvent", "Claim\nconcluded", 1090, r4 + 17, "lane_finance"),
    ]

    f = [
        Flow("s1", "a1"), Flow("a1", "a2"), Flow("a2", "g1"),
        Flow("g1", "a3", "no", "vh"), Flow("a3", "e1"),
        Flow("g1", "a4", "yes"),
        Flow("a4", "b1", "", "loop"),
        Flow("b1", "b2"), Flow("b2", "b3"), Flow("b3", "g2"),
        Flow("g2", "c1", "COMPLEX", "vh"),
        Flow("g2", "c2", "STANDARD", "vh"),
        Flow("g2", "c3", "SIU_REFERRAL", "vh"),
        Flow("g2", "d1", "FAST_TRACK", "vh"),
        Flow("c1", "e2", "", "hv"), Flow("c2", "e2", "", "hv"),
        Flow("c3", "e2", "", "hv"), Flow("d1", "e2"),
    ]

    return Model("Process_ToBe", "Motor claim handling (To-Be)", lanes, n, f, width=1240, annotations=[(60, 925, "Shaded tasks are automated. Humans are retained only " "where the decision carries judgement or liability.")])
