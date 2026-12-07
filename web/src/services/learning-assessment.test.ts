import { describe, expect, it } from "vitest";
import { assessDiagnostic, publicDiagnostic } from "./learning-assessment";

const tracks = ["python", "web", "devops"] as const;
// Answers are explicit fixtures tied to the authored question versions.
const answers = { python: [1, 0, 2, 1, 0, 2], web: [0, 2, 1, 0, 2, 1], devops: [2, 1, 0, 2, 1, 0] };

describe.each(tracks)("diagnostic v2 %s", track => {
  it("publishes six situational questions without keys or explanations", () => {
    const result = publicDiagnostic(track);
    expect(result.version).toBe("v2");
    expect(result.questions).toHaveLength(6);
    expect(new Set(result.questions.map(q => q.id)).size).toBe(6);
    expect(result.questions.map(q => q.stage)).toEqual([0, 0, 1, 1, 2, 2]);
    for (const question of result.questions) {
      expect(question.prompt.length).toBeGreaterThan(60);
      expect(question.options).toHaveLength(4);
      expect(question.options[3]).toBe("Chưa biết / chưa thực hành");
      expect(Object.keys(question).sort()).toEqual(["id", "options", "prompt", "skill", "stage"]);
    }
    expect(JSON.stringify(result)).not.toMatch(/"correct"|"explanation"/);
  });
  it("scores all correct and provides useful review after submission", () => {
    const result = assessDiagnostic(track, answers[track]);
    expect(result).toMatchObject({ version: "v2", score: 3, correct_count: 6, total: 6, level: "intermediate" });
    expect(result.skills.map(s => [s.score, s.total])).toEqual([[2, 2], [2, 2], [2, 2]]);
    expect(result.review.map(q => q.correct)).toEqual(answers[track]);
    expect(result.review.every(q => q.explanation.length > 50)).toBe(true);
    expect(assessDiagnostic(track, answers[track])).toEqual(result);
  });
  it("does not award points for not knowing and shows every skill gap", () => {
    const result = assessDiagnostic(track, [3, 3, 3, 3, 3, 3]);
    expect(result).toMatchObject({ score: 0, correct_count: 0, level: "beginner" });
    expect(result.skills.every(s => s.score === 0 && s.total === 2)).toBe(true);
    expect(result.review.every(q => q.selected === 3 && q.correct !== 3)).toBe(true);
  });
  it("does not advance five-of-six when a prerequisite is missing", () => {
    const submitted = [...answers[track]];
    submitted[0] = 3;
    expect(assessDiagnostic(track, submitted)).toMatchObject({ correct_count: 5, level: "beginner" });
    submitted[0] = answers[track][0];
    submitted[4] = 3;
    expect(assessDiagnostic(track, submitted)).toMatchObject({ correct_count: 5, level: "intermediate" });
  });
  it.each([undefined, null, [], [0, 1, 2], [0, 1, 2, 0, 1, 2, 0], [0, 1, 2, 0, 1, 4], [0, 1, 2, 0, 1, -1], [0, 1, 2, 0, 1, 1.5], [0, 1, 2, 0, 1, "2"]])("rejects invalid answer payload %j", input => {
    expect(() => assessDiagnostic(track, input)).toThrow();
  });
  it("does not let public question mutations corrupt later assessments", () => {
    const published = publicDiagnostic(track);
    published.questions[0].options[0] = "tampered";
    expect(publicDiagnostic(track).questions[0].options[0]).not.toBe("tampered");
    expect(assessDiagnostic(track, answers[track]).correct_count).toBe(6);
  });
});
