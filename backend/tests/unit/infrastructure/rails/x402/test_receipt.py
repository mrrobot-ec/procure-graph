from procuregraph.infrastructure.rails.x402.receipt import ReceiptState, explorer_url


def test_receipt_vocabulary_and_explorer_are_canonical() -> None:
    tx_hash = "0xabc"

    assert [state.value for state in ReceiptState] == ["settled", "failed", "unknown"]
    assert explorer_url(tx_hash) == f"https://testnet.monadexplorer.com/tx/{tx_hash}"
