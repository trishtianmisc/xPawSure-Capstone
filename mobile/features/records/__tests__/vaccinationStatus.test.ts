import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import { vaccinationStatus } from '../lib/vaccinationStatus.ts'

function daysFromToday(days: number): string {
  const date = new Date()
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

describe('vaccinationStatus', () => {
  it('does not keep an old dose overdue after a newer dose is recorded', () => {
    assert.equal(vaccinationStatus('2000-01-01', false), null)
  })

  it('keeps the latest dose overdue until another dose is recorded', () => {
    assert.deepEqual(vaccinationStatus('2000-01-01', true), {
      label: 'Overdue',
      tone: 'overdue',
    })
  })

  it('has no due status when the latest dose has no due date', () => {
    assert.equal(vaccinationStatus(null, true), null)
  })

  it('treats a dose due within fourteen days as due', () => {
    assert.deepEqual(vaccinationStatus(daysFromToday(14), true), {
      label: 'Due in 14d',
      tone: 'due',
    })
  })

  it('treats a dose due today as due', () => {
    assert.deepEqual(vaccinationStatus(daysFromToday(0), true), {
      label: 'Due in 0d',
      tone: 'due',
    })
  })

  it('treats a dose due beyond fourteen days as up to date', () => {
    assert.deepEqual(vaccinationStatus(daysFromToday(15), true), {
      label: 'Up to date',
      tone: 'ok',
    })
  })

  it('treats a yesterday due date as overdue', () => {
    assert.deepEqual(vaccinationStatus(daysFromToday(-1), true), {
      label: 'Overdue',
      tone: 'overdue',
    })
  })
})
