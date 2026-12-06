// Copyright 2026 AshleySama
// SPDX-License-Identifier: Apache-2.0

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const app = fs.readFileSync(path.resolve(__dirname, '../../frontend/app.js'), 'utf8');
const ctx = vm.createContext({});

// Extract pure helper slices for list preview sanitization & hardware summary formatting
const previewSlice = app.slice(app.indexOf('function hasNoteTable('), app.indexOf('function renderSearchReason('));
const hwSlice = app.slice(app.indexOf('function formatHardwareProfileSummary('), app.indexOf('function renderHardwareProfileUi('));
vm.runInContext(previewSlice, ctx);
vm.runInContext(hwSlice, ctx);

// 1. Markdown noise removal in list preview
const noisyMoc = '# 📘 MOC: 工作\n## 人工智能战略与技术背景\n请参见 [[微软人工智能公开课概览]] 与 [内部规范](https://example.com)。';
const cleanMoc = ctx.resultPreviewText(noisyMoc);
assert(!cleanMoc.includes('#'), `Expected no raw heading hashes, got: ${cleanMoc}`);
assert(!cleanMoc.includes('[['), `Expected no raw wiki brackets, got: ${cleanMoc}`);
assert(cleanMoc.includes('微软人工智能公开课概览'), `Expected wiki title text preserved, got: ${cleanMoc}`);
assert(cleanMoc.includes('内部规范'), `Expected markdown link text preserved, got: ${cleanMoc}`);

const noisyTable = '以下是场景清单：\n| 编号 | Agent 名称 | 核心功能 |\n| --- | :---: | --- |\n| A-01 | 合同核对 | 条款定位 |';
const cleanTable = ctx.resultPreviewText(noisyTable);
assert(!cleanTable.includes('|'), `Expected no raw table pipes, got: ${cleanTable}`);
assert(!cleanTable.includes('---'), `Expected separator row stripped, got: ${cleanTable}`);
assert(cleanTable.includes('编号 · Agent 名称 · 核心功能'), `Expected dot-separated fields, got: ${cleanTable}`);
assert.equal(ctx.hasNoteTable(noisyTable), true);
assert.equal(ctx.hasNoteTable('普通段落文字，不含任何表格。'), false);

// 2. Hardware profile summary formatting
const hybrid = ctx.formatHardwareProfileSummary({
  mode: 'auto',
  logical_cores: 12,
  physical_cores: 10,
  performance_cores: 2,
  efficiency_cores: 8,
  is_hybrid: true,
  gpu_offload_supported: false,
  llm_threads: 4,
  llm_n_gpu_layers: 0,
});
assert(hybrid.pillText.includes('自动识别') && hybrid.pillText.includes('4核调度'));
assert(hybrid.detailText.includes('2大核+8能效核'));

const gpu = ctx.formatHardwareProfileSummary({
  mode: 'turbo',
  logical_cores: 32,
  physical_cores: 16,
  performance_cores: 16,
  efficiency_cores: 0,
  is_hybrid: false,
  gpu_offload_supported: true,
  llm_threads: 8,
  llm_n_gpu_layers: -1,
});
assert(gpu.pillText.includes('性能满血') && gpu.pillText.includes('GPU 加速'));

console.log('PASS workbench polish helpers: markdown excerpt cleaning, table detection, hardware profile summary');
