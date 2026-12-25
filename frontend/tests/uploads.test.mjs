import assert from "node:assert/strict";
import { test } from "node:test";

import { uploadLimitText, uploadProblem } from "../lib/uploads.mjs";

const limits = { max_file_bytes: 1024, max_file_size_text: "1 KiB", max_files_per_submission: 3 };
const file = (name, size) => ({ name, size });

test("files over the configured size are refused by name, exactly at the limit allowed", () => {
  assert.equal(uploadProblem([file("fits.txt", 1024)], limits), null);
  const problem = uploadProblem([file("fits.txt", 1), file("big.pdf", 1025)], limits);
  assert.match(problem, /big\.pdf.*1 KiB.*Nothing was added/);
  assert.doesNotMatch(problem, /fits\.txt/);
});

test("the file count includes files already attached", () => {
  const two = [file("a", 1), file("b", 1)];
  assert.equal(uploadProblem(two, limits, 1), null);
  assert.match(uploadProblem(two, limits, 2), /can hold 3 files and has 2/);
});

test("without known limits the backend decides", () => {
  assert.equal(uploadProblem([file("big", 1e12)], null), null);
  assert.match(uploadLimitText(null), /could not be loaded/);
  assert.match(uploadLimitText(limits), /1 KiB per file and 3 files/);
});
