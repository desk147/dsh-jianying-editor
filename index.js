import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN_DIR = dirname(fileURLToPath(import.meta.url))
const SKILL_DIR = join(PLUGIN_DIR, 'skills', 'jianying-editor')

export const name = 'jianying-editor-skill'
export const inject = ['skills']

const DESCRIPTION =
  'Create editable Jianying Pro 5.9 drafts from clips: trims and ordering, optional SRT subtitles, and ' +
  'reference-video color matching baked into intermediate clips.'

const WHEN_TO_USE =
  'Use when the user wants to operate old Jianying (剪映专业版 5.9) to make a simple edit and/or match the ' +
  'color look of a reference video. Not for the new official Jianying MCP or AI color clone.'

export function apply(ctx) {
  const content = readFileSync(join(SKILL_DIR, 'SKILL.md'), 'utf8')
    .replace(/^---[\s\S]*?---\s*/u, '')
    .trim()

  ctx.skills.register({
    name: 'jianying-editor',
    description: DESCRIPTION,
    whenToUse: WHEN_TO_USE,
    content,
    source: 'runtime',
    invocation: { modelInvocable: true, userInvocable: true },
    resourceBase: { kind: 'directory', path: SKILL_DIR },
  })
}
