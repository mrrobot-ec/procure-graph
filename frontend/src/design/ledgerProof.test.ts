import { describe, expect, it } from 'vitest'

import { required } from '../test/required'
import { FULL_VIEW_MODEL } from '../test/viewModelFixture'
import { proofForLedgerLine } from './ledgerProof'

describe('proofForLedgerLine', () => {
  it('maps every ledger line by its immutable event sequence', () => {
    const first = required(FULL_VIEW_MODEL.ledger[0])
    const second = required(FULL_VIEW_MODEL.ledger[1])
    expect(proofForLedgerLine(FULL_VIEW_MODEL, first)?.title).toBe('payment.settled')
    expect(proofForLedgerLine(FULL_VIEW_MODEL, second)?.links[0]?.label).toBe('0xbudgetflow-audition')
  })
})
