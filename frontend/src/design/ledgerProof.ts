import type { LedgerLine, MissionViewModel, Proof } from '../state/viewModel'

export function proofForLedgerLine(
  model: MissionViewModel,
  line: LedgerLine,
): Proof | null {
  return model.proofFor(line.eventSeq.toString())
}
