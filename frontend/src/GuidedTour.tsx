import { useCallback, useEffect, useMemo, useState } from "react";
import { CircleHelp, ChevronLeft, ChevronRight, X } from "lucide-react";

type TourStep = { target: string; title: string; body: string; activate?: string };

type Props = { context: string };

const tours: Record<string, TourStep[]> = {
  overview: [
    { target: '[data-tour="workspace-nav"]', title: "Your workspace", body: "Your projects live here. Use the sidebar to return to your overview, open your project list or explore public projects." },
    { target: '[data-tour="welcome-actions"]', title: "Start a project", body: "Create a project when you are ready to develop an idea. You can invite collaborators as the project takes shape." },
    { target: '[data-tour="creative-journey"]', title: "The creative journey", body: "StoryForge takes a project from its first idea through planning, filming, editing and release." },
  ],
  projects: [
    { target: '[data-tour="workspace-nav"]', title: "Find your projects", body: "Open a project from your project list, or create a new one to begin a production." },
    { target: '[data-tour="projects-content"]', title: "Your project library", body: "Each project is its own workspace. Open one to continue its story and production." },
  ],
  "project:Overview": [
    { target: '[data-tour="project-tabs"]', title: "Your production stages", body: "Move between the project overview, story development, pre-production, Studio, post-production and delivery. Some stages appear as the project progresses." },
    { target: '[data-tour="project-overview"]', title: "Project overview", body: "Keep the premise, project details, current stage and creative team together here." },
  ],
  "project:Story": [
    { target: '[data-tour="project-tabs"]', title: "Story workspace", body: "The Story stage is where contributions, revisions and the shared narrative are developed and reviewed." },
    { target: '[data-tour="story-workspace"]', title: "Develop the narrative", body: "Work with story contributions, suggestions and revisions. Documentary projects also include research and factual-claim tools." },
  ],
  "project:Storyboard": [
    { target: '[data-tour="project-tabs"]', title: "Pre-production", body: "Turn the approved story into the practical plan for filming." },
    { target: '[data-tour="preproduction-tabs"]', title: "Scenes, characters and environments", body: "Build the scene list, define the characters and prepare the environments. Series projects also have season and episode structure." },
    { target: '[data-tour="preproduction-workspace"]', title: "Prepare the production", body: "Keep scene details and visual continuity organised before entering Studio." },
  ],
  "project:Studio": [
    { target: '[data-tour="project-tabs"]', title: "Studio", body: "Studio is the filming workspace. Set up a scene, capture performances and prepare AI-generated shots." },
    { target: '[data-tour="studio-tabs"]', title: "Three filming steps", body: "Stage the scene first, capture performances next, then prepare any replacement or supplementary shots." },
    { target: '[data-tour="studio-guidance"]', title: "Contextual help", body: "This short guide changes with the selected Studio step and explains what to do next." },
    { target: '[data-tour="studio-workspace"]', title: "Stage the scene", body: "Choose a storyboard scene, arrange the set and place the cast before filming." },
    { target: '[data-tour="studio-workspace"]', title: "Capture performances", body: "Switch to Capture to test body and face tracking, record takes and review the performances.", activate: '[data-tour="studio-tabs"] button:nth-child(2)' },
    { target: '[data-tour="studio-workspace"]', title: "Generate additional shots", body: "Switch to Generate shots to prepare AI footage from the scene and its approved visual references. Generated shots remain subject to review.", activate: '[data-tour="studio-tabs"] button:nth-child(3)' },
  ],
  "project:Post-production": [
    { target: '[data-tour="project-tabs"]', title: "Post-production", body: "Bring selected performances and approved generated shots together into your film." },
    { target: '[data-tour="edit-intro"]', title: "Build your film", body: "Start with a working edit. Completed scene masters can later be assembled into the final film." },
    { target: '[data-tour="edit-workspace"]', title: "Edit and finish", body: "Arrange clips, refine timing and sound, then render and review the finished film." },
  ],
  "project:Release": [
    { target: '[data-tour="project-tabs"]', title: "Delivery", body: "Delivery is where you publish a finished edition and manage the public-facing project profile." },
    { target: '[data-tour="release-workspace"]', title: "Publish a finished edition", body: "Create a permanent release snapshot from your finished film master, with its title and synopsis." },
    { target: '[data-tour="profile-workspace"]', title: "Project profile and gallery", body: "Manage the evolving public profile, previews, screenshots and audience feedback separately from the permanent release." },
  ],
};

export default function GuidedTour({ context }: Props) {
  const [active, setActive] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [welcome, setWelcome] = useState(false);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const steps = useMemo(() => tours[context] || tours.overview, [context]);
  const step = steps[Math.min(stepIndex, steps.length - 1)];

  useEffect(() => {
    try {
      setWelcome(!window.localStorage.getItem("storyforge.guided-help.introduced"));
    } catch { setWelcome(false); }
  }, []);

  const closeWelcome = useCallback(() => {
    setWelcome(false);
    try { window.localStorage.setItem("storyforge.guided-help.introduced", "1"); } catch { /* storage may be unavailable */ }
  }, []);

  const updateRect = useCallback(() => {
    if (!active || !step) return;
    const element = document.querySelector(step.target);
    if (!element) { setRect(null); return; }
    const bounds = element.getBoundingClientRect();
    setRect(bounds.width > 0 && bounds.height > 0 ? bounds : null);
  }, [active, step]);

  useEffect(() => {
    if (!active) return;
    if (step.activate) document.querySelector<HTMLElement>(step.activate)?.click();
    const timer = window.setTimeout(() => {
      const element = document.querySelector(step.target);
      element?.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
      window.setTimeout(updateRect, 240);
    }, step.activate ? 360 : 80);
    const onChange = () => updateRect();
    window.addEventListener("resize", onChange);
    window.addEventListener("scroll", onChange, true);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("resize", onChange);
      window.removeEventListener("scroll", onChange, true);
    };
  }, [active, updateRect]);

  useEffect(() => {
    if (!active) return;
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === "Escape") setActive(false); };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [active]);

  const start = () => { closeWelcome(); setStepIndex(0); setActive(true); };
  const finish = () => { setActive(false); setRect(null); };
  const next = () => {
    if (stepIndex >= steps.length - 1) finish();
    else setStepIndex(index => index + 1);
  };

  return <>
    <div className="guided-help-control">
      <button type="button" className="guided-help-button" onClick={start} aria-label="Open guided help">
        <CircleHelp size={15} /> Help
      </button>
      {welcome && !active && <div className="guided-welcome" role="status">
        <button type="button" className="guided-welcome-close" onClick={closeWelcome} aria-label="Dismiss welcome"><X size={14} /></button>
        <strong>New to StoryForge?</strong>
        <p>Take a short tour of this workspace. You can replay it whenever you need help.</p>
        <button type="button" className="guided-welcome-start" onClick={start}>Take the tour <ChevronRight size={14} /></button>
      </div>}
    </div>
    {active && step && <>
      <div className="guided-tour-shade" aria-hidden="true" />
      {rect && <div className="guided-tour-spotlight" style={{ top: rect.top - 7, left: rect.left - 7, width: rect.width + 14, height: rect.height + 14 }} aria-hidden="true" />}
      <section className="guided-tour-card" role="dialog" aria-modal="true" aria-labelledby="guided-tour-title">
        <div className="guided-tour-meta"><span>WORKSPACE GUIDE</span><span>{stepIndex + 1} of {steps.length}</span></div>
        <h2 id="guided-tour-title">{step.title}</h2>
        <p>{step.body}</p>
        {!rect && <small className="guided-tour-note">This area is not visible yet. You can continue, or close the tour and open the relevant stage.</small>}
        <div className="guided-tour-progress"><span style={{ width: `${((stepIndex + 1) / steps.length) * 100}%` }} /></div>
        <div className="guided-tour-actions">
          <button type="button" className="guided-tour-skip" onClick={finish}>Close tour</button>
          <div>
            <button type="button" className="guided-tour-back" onClick={() => setStepIndex(index => Math.max(0, index - 1))} disabled={stepIndex === 0}><ChevronLeft size={15} /> Back</button>
            <button type="button" className="guided-tour-next" onClick={next}>{stepIndex === steps.length - 1 ? "Finish" : "Next"} <ChevronRight size={15} /></button>
          </div>
        </div>
      </section>
    </>}
  </>;
}
