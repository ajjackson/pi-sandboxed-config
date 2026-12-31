import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";
import {
	hasValidAdcCredentials,
	resolveAdcCredentialsPath,
} from "../extensions/pi-vertex-filter/credentials.ts";

function withTempDir<T>(run: (dir: string) => T): T {
	const dir = mkdtempSync(join(tmpdir(), "vertex-credentials-test-"));
	try {
		return run(dir);
	} finally {
		rmSync(dir, { recursive: true, force: true });
	}
}

describe("pi-vertex-filter credentials", () => {
	it("resolves credentials path from config, then env, then default", () => {
		assert.equal(
			resolveAdcCredentialsPath(
				{ googleApplicationCredentials: "  /config/key.json  " },
				{ GOOGLE_APPLICATION_CREDENTIALS: "/env/key.json" },
				"/default/key.json",
			),
			"/config/key.json",
		);
		assert.equal(
			resolveAdcCredentialsPath(
				{},
				{ GOOGLE_APPLICATION_CREDENTIALS: "/env/key.json" },
				"/default/key.json",
			),
			"/env/key.json",
		);
		assert.equal(
			resolveAdcCredentialsPath({}, {}, "/default/key.json"),
			"/default/key.json",
		);
	});

	it("rejects missing, empty, malformed, and fieldless files", () => {
		withTempDir((dir) => {
			const missing = join(dir, "missing.json");
			const empty = join(dir, "empty.json");
			const malformed = join(dir, "malformed.json");
			const fieldless = join(dir, "fieldless.json");
			writeFileSync(empty, "");
			writeFileSync(malformed, "{not json");
			writeFileSync(fieldless, JSON.stringify({ foo: "bar" }));

			assert.equal(hasValidAdcCredentials(missing), false);
			assert.equal(hasValidAdcCredentials(empty), false);
			assert.equal(hasValidAdcCredentials(malformed), false);
			assert.equal(hasValidAdcCredentials(fieldless), false);
		});
	});

	it("accepts service account and user ADC credential files", () => {
		withTempDir((dir) => {
			const serviceAccount = join(dir, "service-account.json");
			const userAdc = join(dir, "user-adc.json");
			writeFileSync(
				serviceAccount,
				JSON.stringify({ private_key: "key", client_email: "a@b.c" }),
			);
			writeFileSync(
				userAdc,
				JSON.stringify({ refresh_token: "token", client_id: "id" }),
			);

			assert.equal(hasValidAdcCredentials(serviceAccount), true);
			assert.equal(hasValidAdcCredentials(userAdc), true);
		});
	});
});
