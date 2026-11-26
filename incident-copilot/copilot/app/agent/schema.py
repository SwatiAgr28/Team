# Phase 7: Pydantic schemas for Root Cause Analysis (Section 9.4)
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


CategoryType = Literal[
    "cpu_saturation",
    "memory_leak",
    "db_connection_pool_exhaustion",
    "slow_database",
    "bad_deployment",
    "network_tcp_leak",
    "dependency_failure",
    "unknown",
]

EvidenceSource = Literal["logs", "metrics", "tcp", "db", "changes", "endpoints"]


class EvidenceItem(BaseModel):
    source: EvidenceSource
    observation: str
    supports: str


class TimelineItem(BaseModel):
    ts: str
    event: str


class RemediationItem(BaseModel):
    priority: int
    action: str
    command: Optional[str] = None


class RootCauseResult(BaseModel):
    root_cause: str = Field(..., description="One sentence summary of the root cause")
    category: CategoryType = Field(..., description="Root cause category")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")
    summary: str = Field(..., description="2-3 sentence plain-English explanation")
    evidence: List[EvidenceItem] = Field(default_factory=list, description="Retrieved supporting evidence items")
    timeline: List[TimelineItem] = Field(default_factory=list, description="Chronological timeline of observed events")
    blast_radius: str = Field(..., description="Affected endpoints, user impact, and failure scope")
    ruled_out: List[str] = Field(default_factory=list, description="Categories ruled out with rationale")
    remediation: List[RemediationItem] = Field(default_factory=list, description="Prioritized remediation actions")
    missing_information: List[str] = Field(default_factory=list, description="Missing telemetries or inconclusive signals")

    def apply_confidence_rules(self) -> "RootCauseResult":
        """Enforce Section 9.4 confidence rules:
        - Cap at 0.6 if fewer than 2 distinct evidence sources
        - Cap at 0.5 if category == 'unknown'
        - Round confidence to 2 decimal places
        """
        conf = float(self.confidence)
        distinct_sources = len({item.source for item in self.evidence})

        if distinct_sources < 2:
            conf = min(conf, 0.60)
        if self.category == "unknown":
            conf = min(conf, 0.50)

        self.confidence = round(max(0.0, min(1.0, conf)), 2)
        return self
