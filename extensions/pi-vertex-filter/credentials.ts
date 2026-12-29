import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const DEFAULT_ADC_PATH = join(
	homedir(),
	".config",
	"gcloud",
	"application_default_credentials.json",
);

function nonEmptyString(value: unknown): value is string {
	return typeof value === "string" && value.trim().length > 0;
}

export function resolveAdcCredentialsPath(
	config: { googleApplicationCredentials?: string } = {},
	env: NodeJS.ProcessEnv = process.env,
	defaultAdcPath: string = DEFAULT_ADC_PATH,
): string {
	const configured = config.googleApplicationCredentials?.trim();
	if (configured) return configured;
	const fromEnv = env.GOOGLE_APPLICATION_CREDENTIALS?.trim();
	if (fromEnv) return fromEnv;
	return defaultAdcPath;
}

/** Return True only for an existing, non-empty JSON file with recognized ADC fields. */
export function hasValidAdcCredentials(credentialsPath: string): boolean {
	if (!credentialsPath || !existsSync(credentialsPath)) return false;
	let raw: string;
	try {
		raw = readFileSync(credentialsPath, "utf-8");
	} catch {
		return false;
	}
	if (!raw.trim()) return false;
	let parsed: unknown;
	try {
		parsed = JSON.parse(raw);
	} catch {
		return false;
	}
	if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
		return false;
	}
	const data = parsed as Record<string, unknown>;
	const serviceAccount =
		nonEmptyString(data.private_key) && nonEmptyString(data.client_email);
	const userAdc =
		nonEmptyString(data.refresh_token) && nonEmptyString(data.client_id);
	return serviceAccount || userAdc;
}
