import { useMemo, useState } from "react";
import { ExternalLink, LockKeyhole, Sparkles, Trophy } from "lucide-react";
import { Card, Pill } from "./ui";
import "./SkillTree.css";

type SkillMilestone = {
  id: number;
  name: string;
  progress: number;
  xp: number;
  reward?: string;
  unlocked?: boolean;
};

type Skill = {
  id: number;
  name: string;
  description: string;
  activityUrl?: string;
  progress: number;
  completed: boolean;
  currentLevel: number;
  totalLevels: number;
  milestones: SkillMilestone[];
};

export function SkillTree({ skills }: { skills: Skill[] }) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const items = useMemo(() => (Array.isArray(skills) ? skills : []), [skills]);
  const selected = items.find((skill) => skill.id === selectedId) || items[0];

  return (
    <section className="yq-skill-tree" aria-labelledby="yq-skill-tree-title">
      <div className="yq-skill-tree-heading">
        <div>
          {/* <span className="yq-kid-eyebrow"><Sparkles size={14} /> YOUR SKILL QUESTS</span> */}
          <h2 id="yq-skill-tree-title">Skill tree</h2>
          <p>Every step you take grows a new skill. Your trail updates as your team adds milestones.</p>
        </div>
        <Pill>{items.filter((skill) => skill.completed).length}/{items.length} complete</Pill>
      </div>

      {items.length === 0 ? (
        <Card className="yq-skill-tree-empty">
          <span className="yq-skill-tree-empty-icon" aria-hidden="true">🌱</span>
          <div><strong>Your skill tree is waiting to grow</strong><p>Your youth worker will add new skill quests here.</p></div>
        </Card>
      ) : (
        <div className="yq-skill-tree-layout">
          <div className="yq-skill-tree-map" role="group" aria-label="Your assigned skills">
            {items.map((skill, index) => {
              const active = selected?.id === skill.id;
              return (
                <button
                  type="button"
                  key={skill.id}
                  className={`yq-skill-tree-node${active ? " is-selected" : ""}${skill.completed ? " is-complete" : ""}`}
                  onClick={() => setSelectedId(active ? null : skill.id)}
                  aria-pressed={active}
                >
                  <span className="yq-skill-tree-node-art" aria-hidden="true">
                    {skill.completed ? <Trophy size={23} /> : <span>{["🌿", "🧭", "🛠️", "🎨", "🌟"][index % 5]}</span>}
                  </span>
                  <span className="yq-skill-tree-node-copy">
                    <strong>{skill.name}</strong>
                    <small>Level {Math.max(1, skill.currentLevel || 1)} of {Math.max(1, skill.totalLevels || 1)}</small>
                    <span className="yq-skill-tree-mini-track"><i style={{ width: `${Math.max(0, Math.min(100, skill.progress || 0))}%` }} /></span>
                  </span>
                  <span className="yq-skill-tree-node-chevron" aria-hidden="true">{active ? "−" : "+"}</span>
                </button>
              );
            })}
          </div>

          {selected && (
            <Card className="yq-skill-tree-detail">
              <div className="yq-skill-tree-detail-top">
                <span className="yq-skill-tree-detail-art" aria-hidden="true">{selected.completed ? "🏆" : "✨"}</span>
                {/* <div><span className="yq-kid-eyebrow">SKILL PATH</span><h3>{selected.name}</h3></div> */}
                {selected.completed ? <Pill>Mastered</Pill> : <Pill>Level {selected.currentLevel || 1}</Pill>}
              </div>
              <p>{selected.description || "Keep practising to unlock the next step."}</p>
              <div className="yq-skill-tree-progress-label"><strong>{selected.progress || 0}%</strong><span>progress</span></div>
              <div className="yq-skill-tree-track"><i style={{ width: `${Math.max(0, Math.min(100, selected.progress || 0))}%` }} /></div>
              <ol className="yq-skill-tree-levels">
                {(selected.milestones || []).map((milestone) => {
                  const unlocked = Boolean(milestone.unlocked) || Number(selected.progress || 0) >= Number(milestone.progress || 0);
                  return <li key={milestone.id} className={unlocked ? "is-unlocked" : "is-locked"}>
                    <span className="yq-skill-tree-level-icon">{unlocked ? "✓" : <LockKeyhole size={13} />}</span>
                    <span><strong>{milestone.name}</strong><small>{milestone.progress}% · +{milestone.xp} XP{milestone.reward ? ` · ${milestone.reward}` : ""}</small></span>
                    <Pill>{unlocked ? "Unlocked" : "Locked"}</Pill>
                  </li>;
                })}
              </ol>
              {selected.activityUrl && <a className="yq-skill-tree-activity" href={selected.activityUrl} target="_blank" rel="noopener noreferrer">Open activity <ExternalLink size={15} /></a>}
            </Card>
          )}
        </div>
      )}
    </section>
  );
}
