// GET /api/scenarios/runs/<id>/report/pdf: the stored PDF report of a scenario run, shown in the
// browser (inline). POST /api/scenarios/runs/<id>/report makes it.
import { z } from "zod";
import { getReportPdf } from "@/lib/server/scenario-reports";
import { scenarioErrorResponse } from "@/lib/server/scenario-route";

export async function GET(_request: Request, context: { params: Promise<{ id: string }> }) {
  const id = z.uuid().safeParse((await context.params).id);
  if (!id.success) return Response.json({ error: "The run id is not valid." }, { status: 400 });
  try {
    const report = await getReportPdf(id.data);
    if (!report) return Response.json({ error: "The run has no report." }, { status: 404 });
    // The file name is ours (GE-<year>-S<digits>_scenario_report.pdf): no quote or line break in it.
    return new Response(new Uint8Array(report.pdf), {
      headers: {
        "content-type": "application/pdf",
        "content-disposition": `inline; filename="${report.filename}"`,
        "content-length": String(report.pdf.byteLength),
        // A new report version can replace the file at the same address: check each time.
        "cache-control": "private, no-cache",
        "x-content-type-options": "nosniff",
      },
    });
  } catch (error) {
    return scenarioErrorResponse("GET /api/scenarios/runs/<id>/report/pdf", error);
  }
}
