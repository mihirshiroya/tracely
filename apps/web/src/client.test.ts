import { expect, test } from "vitest";
import { client } from "./client";
test("checks the running API", async () => {
  expect((await client.GET("/ready")).data).toEqual({ status: "ready" });
});
