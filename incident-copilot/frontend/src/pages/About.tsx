import React from 'react';
import { ShieldAlert, Zap, GraduationCap } from 'lucide-react';

export const AboutPage: React.FC = () => {
  const problems = [
    {
      num: '01',
      title: 'Log Overload & Alert Fatigue',
      desc: 'Modern distributed architectures generate gigabytes of log data per hour. Engineering teams are overwhelmed by noisy dashboards and manually cross-referencing logs, metrics, network telemetry, and database queries during high-severity outages.',
    },
    {
      num: '02',
      title: 'Detection Without Explanation',
      desc: 'Traditional monitoring solutions fire raw alerts on threshold breaches (e.g. 5xx rate > 10%) without contextual explanation. On-call engineers waste critical MTTR minutes determining whether the breach was caused by bad deploys, thread starvation, or DB connection pool exhaustion.',
    },
    {
      num: '03',
      title: 'Naive LLM Economics at Scale',
      desc: 'Streaming every log line or raw metric into modern foundational LLMs costs thousands of dollars per day and hits harsh rate limits. Continuous LLM monitoring is financially and architecturally non-viable for high-throughput production systems.',
    },
  ];

  const techStack = [
    { category: 'Online ML & Pipeline', items: ['River ML (Half-Space Trees)', 'Drain3 (Log Clustering)', 'NumPy', 'scikit-learn'] },
    { category: 'Backend & Agents', items: ['Python 3.12', 'FastAPI', 'Anthropic Claude 3.5 Sonnet', 'psutil', 'asyncpg / async WebSocket'] },
    { category: 'Storage & Telemetry', items: ['PostgreSQL 16', 'Shared Docker Volumes', 'TCP socket stats', 'Database lock metrics'] },
    { category: 'Frontend & UI', items: ['React 18', 'TypeScript (Strict)', 'Vite', 'Tailwind CSS', 'Recharts', 'TanStack Query 5', 'lucide-react'] },
  ];

  const team = [
    { name: 'Rea Soni', role: 'B.Tech CSE, 7th Sem' },
    { name: 'Swati Kumari Agrawal', role: 'B.Tech CSE, 7th Sem' },
    { name: 'Anushka Kataria', role: 'B.Tech CSE, 7th Sem' },
  ];

  return (
    <div className="space-y-8 max-w-5xl">
      {/* Hero Header */}
      <div className="bg-gradient-to-r from-surface to-surface-2 p-6 sm:p-8 rounded-2xl border border-border">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold bg-primary/20 text-primary border border-primary/30 mb-4">
          <ShieldAlert className="w-3.5 h-3.5" /> B.Tech CSE Semester VII Project (Course 9CS 23.372)
        </div>
        <h1 className="text-3xl sm:text-4xl font-extrabold text-text tracking-tight">
          Incident Copilot
        </h1>
        <p className="text-lg text-primary font-medium mt-1">
          AI-Assisted Automated Incident Detection and Root Cause Analysis
        </p>
        <p className="text-sm sm:text-base text-muted mt-3 max-w-3xl leading-relaxed">
          Incident Copilot collects logs from HTTP services, converts raw lines into structured templates using Drain3,
          and continuously monitors template patterns with an online Half-Space Trees anomaly detector.
          Related anomalies are grouped into incidents and stored in PostgreSQL. Only when a significant incident is detected
          does an AI agent investigate it using multi-modal system telemetry to produce a probable root cause, confidence score,
          and remediation runbook.
        </p>

        {/* Core Thesis Card */}
        <div className="mt-6 p-4 rounded-xl bg-surface/90 border border-border/80 flex items-start gap-3">
          <Zap className="w-5 h-5 text-accent-cyan shrink-0 mt-0.5" />
          <div>
            <span className="text-xs font-bold uppercase tracking-wider text-accent-cyan">Core Thesis to Prove</span>
            <p className="text-sm font-medium text-text mt-0.5 italic">
              "Detect cheaply and continuously; call the expensive LLM only when a real incident needs explaining."
            </p>
          </div>
        </div>
      </div>

      {/* The 3 Problems */}
      <div>
        <h2 className="text-xl font-bold text-text mb-4">Three Problems We Solve</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {problems.map((p) => (
            <div key={p.num} className="bg-surface rounded-xl p-5 border border-border space-y-2">
              <span className="text-xs font-mono font-bold text-primary px-2 py-0.5 rounded bg-primary/10 border border-primary/20">
                Problem {p.num}
              </span>
              <h3 className="text-base font-semibold text-text">{p.title}</h3>
              <p className="text-xs text-muted leading-relaxed">{p.desc}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Architecture Diagram (Inline SVG) */}
      <div className="bg-surface rounded-xl p-6 border border-border space-y-4">
        <div>
          <h2 className="text-xl font-bold text-text">System Architecture & Data Flow</h2>
          <p className="text-xs text-muted mt-1">
            Section 2 Architectural Diagram: Streaming multi-stage ingestion, online ML clustering, and gated agentic RCA.
          </p>
        </div>

        <div className="w-full overflow-x-auto p-4 bg-surface-2/60 rounded-xl border border-border flex justify-center">
          <svg
            viewBox="0 0 920 460"
            className="w-full max-w-[900px] h-auto font-sans"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            {/* Background Grid Accent */}
            <defs>
              <linearGradient id="primaryGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#6C8CFF" stopOpacity="0.2" />
                <stop offset="100%" stopColor="#22D3EE" stopOpacity="0.05" />
              </linearGradient>
              <linearGradient id="aiGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#A78BFA" stopOpacity="0.25" />
                <stop offset="100%" stopColor="#6C8CFF" stopOpacity="0.1" />
              </linearGradient>
            </defs>

            {/* Loadgen Box */}
            <rect x="20" y="80" width="130" height="70" rx="8" fill="#121A2F" stroke="#26325A" strokeWidth="2" />
            <text x="85" y="112" fill="#E6EAF5" fontSize="13" fontWeight="bold" textAnchor="middle">loadgen</text>
            <text x="85" y="132" fill="#8A94B8" fontSize="10" textAnchor="middle">HTTP Traffic (8 RPS)</text>

            {/* Demo App Box */}
            <rect x="20" y="220" width="130" height="90" rx="8" fill="#121A2F" stroke="#26325A" strokeWidth="2" />
            <text x="85" y="250" fill="#E6EAF5" fontSize="13" fontWeight="bold" textAnchor="middle">demo_app</text>
            <text x="85" y="270" fill="#8A94B8" fontSize="10" textAnchor="middle">Shop (6 Faults)</text>
            <text x="85" y="290" fill="#22D3EE" fontSize="10" textAnchor="middle">/_metrics | /_fault/*</text>

            {/* Shared Volume */}
            <rect x="210" y="220" width="140" height="90" rx="8" fill="#121A2F" stroke="#26325A" strokeWidth="2" strokeDasharray="4 4" />
            <text x="280" y="250" fill="#E6EAF5" fontSize="12" fontWeight="bold" textAnchor="middle">Shared Volume</text>
            <text x="280" y="272" fill="#8A94B8" fontSize="10" textAnchor="middle">app.log</text>
            <text x="280" y="292" fill="#8A94B8" fontSize="10" textAnchor="middle">changes.log</text>

            {/* COPILOT CONTAINER */}
            <rect x="400" y="30" width="300" height="400" rx="12" fill="url(#primaryGrad)" stroke="#6C8CFF" strokeWidth="2" />
            <text x="550" y="60" fill="#6C8CFF" fontSize="14" fontWeight="bold" textAnchor="middle">COPILOT PIPELINE & AGENT</text>

            {/* Pipeline Stage 1 */}
            <rect x="420" y="80" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="102" fill="#E6EAF5" fontSize="11" textAnchor="middle">1. Collector (Tail file streams)</text>

            {/* Pipeline Stage 2 */}
            <rect x="420" y="125" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="147" fill="#E6EAF5" fontSize="11" textAnchor="middle">2. Parser (Drain3 Token Tree)</text>

            {/* Pipeline Stage 3 */}
            <rect x="420" y="170" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="192" fill="#E6EAF5" fontSize="11" textAnchor="middle">3. Windower (10s Feature Vectors)</text>

            {/* Pipeline Stage 4 */}
            <rect x="420" y="215" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="237" fill="#22D3EE" fontSize="11" fontWeight="bold" textAnchor="middle">4. Online Detector (River HST)</text>

            {/* Pipeline Stage 5 */}
            <rect x="420" y="260" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="282" fill="#E6EAF5" fontSize="11" textAnchor="middle">5. Incident Manager (Correlation)</text>

            {/* Pipeline Stage 6 */}
            <rect x="420" y="305" width="260" height="34" rx="6" fill="#1A2440" stroke="#26325A" />
            <text x="550" y="327" fill="#E6EAF5" fontSize="11" textAnchor="middle">6. Telemetry Sampler (Host, DB, TCP)</text>

            {/* Pipeline Stage 7 (AI Agent) */}
            <rect x="420" y="350" width="260" height="55" rx="6" fill="url(#aiGrad)" stroke="#A78BFA" strokeWidth="1.5" />
            <text x="550" y="374" fill="#A78BFA" fontSize="12" fontWeight="bold" textAnchor="middle">7. AI RCA Agent (Gated Investigation)</text>
            <text x="550" y="392" fill="#8A94B8" fontSize="10" textAnchor="middle">Claude 3.5 Sonnet + 9 Evidence Tools</text>

            {/* Postgres DB */}
            <rect x="750" y="80" width="140" height="110" rx="8" fill="#121A2F" stroke="#26325A" strokeWidth="2" />
            <text x="820" y="125" fill="#E6EAF5" fontSize="13" fontWeight="bold" textAnchor="middle">PostgreSQL 16</text>
            <text x="820" y="145" fill="#8A94B8" fontSize="10" textAnchor="middle">Incidents, Samples,</text>
            <text x="820" y="160" fill="#8A94B8" fontSize="10" textAnchor="middle">Templates, Logs</text>

            {/* Frontend Dashboard */}
            <rect x="750" y="260" width="140" height="100" rx="8" fill="#121A2F" stroke="#34D399" strokeWidth="2" />
            <text x="820" y="295" fill="#34D399" fontSize="13" fontWeight="bold" textAnchor="middle">Dashboard UI</text>
            <text x="820" y="315" fill="#8A94B8" fontSize="10" textAnchor="middle">React 18 + Vite</text>
            <text x="820" y="335" fill="#E6EAF5" fontSize="10" textAnchor="middle">WebSocket + REST</text>

            {/* Connectors & Arrows */}
            {/* Loadgen -> demo_app */}
            <path d="M 85 150 L 85 220" stroke="#8A94B8" strokeWidth="2" strokeDasharray="3 3" />
            {/* demo_app -> Shared Volume */}
            <path d="M 150 265 L 210 265" stroke="#8A94B8" strokeWidth="2" markerEnd="url(#arrow)" />
            {/* Shared Volume -> Collector */}
            <path d="M 350 265 L 380 265 L 380 97 L 420 97" stroke="#6C8CFF" strokeWidth="2" />
            {/* Pipeline Stage Connectors */}
            <path d="M 550 114 L 550 125" stroke="#8A94B8" strokeWidth="1.5" />
            <path d="M 550 159 L 550 170" stroke="#8A94B8" strokeWidth="1.5" />
            <path d="M 550 204 L 550 215" stroke="#8A94B8" strokeWidth="1.5" />
            <path d="M 550 249 L 550 260" stroke="#8A94B8" strokeWidth="1.5" />
            <path d="M 550 294 L 550 305" stroke="#8A94B8" strokeWidth="1.5" />
            <path d="M 550 339 L 550 350" stroke="#A78BFA" strokeWidth="2" />
            {/* Incident Mgr & Sampler -> Postgres */}
            <path d="M 680 135 L 750 135" stroke="#8A94B8" strokeWidth="2" />
            {/* Pipeline -> Dashboard UI */}
            <path d="M 680 310 L 750 310" stroke="#34D399" strokeWidth="2" />
          </svg>
        </div>
      </div>

      {/* Tech Stack Matrix */}
      <div>
        <h2 className="text-xl font-bold text-text mb-4">Technology Stack</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {techStack.map((stack) => (
            <div key={stack.category} className="bg-surface rounded-xl p-5 border border-border space-y-3">
              <h3 className="text-sm font-semibold text-text">{stack.category}</h3>
              <div className="flex flex-wrap gap-2">
                {stack.items.map((tech) => (
                  <span
                    key={tech}
                    className="px-2.5 py-1 rounded-lg text-xs font-mono font-medium bg-surface-2 border border-border text-text"
                  >
                    {tech}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Team & Institutional Context */}
      <div className="bg-surface rounded-xl p-6 border border-border space-y-5">
        <div className="flex items-center gap-2 border-b border-border pb-3">
          <GraduationCap className="w-5 h-5 text-primary" />
          <h2 className="text-base font-semibold text-text">Project Team & Academic Credits</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {team.map((member) => (
            <div key={member.name} className="p-4 rounded-xl bg-surface-2 border border-border">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-full bg-primary/20 border border-primary/40 flex items-center justify-center font-bold text-sm text-primary">
                  {member.name[0]}
                </div>
                <div>
                  <div className="text-sm font-semibold text-text">{member.name}</div>
                  <div className="text-xs text-muted">{member.role}</div>
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between text-xs text-muted border-t border-border/60 gap-2">
          <div>
            <span className="font-semibold text-text">Project Mentor:</span> Dr. Somil Jain
          </div>
          <div>
            <span className="font-semibold text-text">Institution:</span> Mody University of Science and Technology
          </div>
          <div>
            <span className="font-semibold text-text">Course:</span> 9CS 23.372 (B.Tech CSE Sem VII)
          </div>
        </div>
      </div>
    </div>
  );
};
