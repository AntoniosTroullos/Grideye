// GET /api/auth/me: the name of the signed-in person, for the sidebar.
import { personSchema } from "@/lib/queries/person";
import { callApi, signedOutResponse } from "@/lib/server/api";

export async function GET() {
  try {
    const response = await callApi("/v1/auth/me");
    return Response.json(personSchema.parse(await response.json()));
  } catch (error) {
    return (
      signedOutResponse(error) ??
      Response.json({ error: "The account is not available now." }, { status: 503 })
    );
  }
}
