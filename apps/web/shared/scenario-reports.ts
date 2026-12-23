// The PDF report of one scenario run (`scenario-report-v1`): the answer of
// GET and POST /api/scenarios/runs/<runId>/report. The PDF itself is at .../report/pdf.
import { z } from "zod";

/** Who wrote the two texts of "State and situation". */
export const reportTextsBySchema = z.enum(["rules"]);
export type ReportTextsBy = z.infer<typeof reportTextsBySchema>;

export const scenarioReportMetaSchema = z.object({
  /** The `scenario_report` row. */
  id: z.uuid(),
  runId: z.uuid(),
  /** The ID printed on the report: GE-<year>-S<4 digits>. */
  reportId: z.string(),
  reportVersion: z.string(),
  filename: z.string(),
  /** The escalation level of the report (sop-v1). */
  level: z.string(),
  textsBy: reportTextsBySchema,
  /** A note on the texts, or null. */
  textFallbackReason: z.string().nullable(),
  pages: z.number().int(),
  byteSize: z.number().int(),
  createdAt: z.iso.datetime(),
  /** The address of the PDF (GET, `application/pdf`). */
  pdfUrl: z.string(),
});
export type ScenarioReportMeta = z.infer<typeof scenarioReportMetaSchema>;

/** GET /api/scenarios/runs/<runId>/report: the report of the run, or null when it has none yet. */
export const scenarioReportStateSchema = z.object({ report: scenarioReportMetaSchema.nullable() });
export type ScenarioReportState = z.infer<typeof scenarioReportStateSchema>;
