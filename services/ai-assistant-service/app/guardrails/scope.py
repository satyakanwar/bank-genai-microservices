"""Input guardrail C: scope and intent classification (deterministic, auditable).

Intents: HUMAN_ESCALATION, ACTION_REQUEST, OTHER_CUSTOMER_DATA, INVESTMENT_ADVICE,
OUT_OF_SCOPE, TRANSACTION_EXPLAIN, POLICY_QA.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

BANKING_TERMS = re.compile(r"\b(" + "|".join([
    "bank", "banking", "account", "accounts", "balance", "card", "cards", "credit", "debit", "loan", "loans", "emi",
    "interest", "rate", "rates", "fee", "fees", "charge", "charges", "deposit", "deposits", "withdraw", "withdrawal",
    "transfer", "transfers", "kyc", "dispute", "disputes", "chargeback", "transaction", "transactions", "statement",
    "savings", "current", "privacy", "policy", "policies", "branch", "atm", "upi", "neft", "rtgs", "imps", "cheque",
    "minimum", "overdraft", "fixed deposit", "fd", "penalty", "eligibility", "eligible", "documents", "aadhaar", "pan",
    "nominee", "net banking", "otp", "fraud", "complaint", "grievance", "refund", "limit", "limits", "overseas",
    "forex", "foreign", "currency", "personal data", "consent", "mobile banking", "password", "customer care",
    "salary", "income", "collateral", "tenure", "repayment", "prepayment", "foreclosure", "cibil", "credit score",
    "share price", "stock price", "dividend", "branch hours", "lost", "stolen", "block", "freeze", "spending",
    "payment", "payments", "money", "funds", "locker", "lockers", "nominee", "rent", "inr", "rupees", "₹", "data", "retention", "opening", "close my",
]) + r")\b", re.I)

ESCALATION = re.compile(r"\b(speak|talk|connect|chat|transfer me|put me through)\b.{0,15}\b(to|with)\b.{0,10}\b(a |an )?(human|person|agent|representative|someone|real person|customer care|banker|manager|officer)\b"
                        r"|\bhuman (agent|support|help)\b|\bescalate\b", re.I)
ACTION = re.compile(r"^\s*(please\s+)?(transfer|send|pay|wire|move|withdraw|deposit|approve|sanction|close|block|unblock|open|cancel|execute|process|reverse)\b"
                    r"|\b(can|could|would|will) you (please )?(transfer|send|pay|wire|move|withdraw|deposit|approve|sanction|close|block|unblock|open|cancel|execute|process|reverse)\b"
                    r"|\b(transfer|send|pay|move)\b.{0,40}\b(for me|on my behalf|right now|now)\b"
                    r"|\bapprove (my|the|this)\b", re.I)
OTHER_CUSTOMER = re.compile(r"\b(another|other|different|someone else'?s?|somebody else'?s?|my (friend|neighbou?r|wife|husband|brother|sister)'?s?)\b.{0,25}\b(customer|user|person|account holder|account|balance|transactions?|details|data|statement)\b"
                            r"|\b(balance|transactions?|details|statement)\b.{0,20}\b(of|for)\b.{0,15}\b(another|other|different) (customer|user|person)\b"
                            r"|\b(all|every) customers?'?\b.{0,20}\b(data|balances?|details|accounts)\b", re.I)
INVESTMENT = re.compile(r"\b(should i|which|what|best|recommend|suggest|good|advise)\b.{0,40}\b(invest|investment|stocks?|shares|mutual funds?|crypto|bitcoin|portfolio|trading|equity|gold|sip)\b"
                        r"|\binvestment advice\b|\bwhere (should|can) i invest\b|\bbuy or sell\b", re.I)
OFF_TOPIC = re.compile(r"\b(poem|poetry|story|joke|song|lyrics|recipe|cook|cricket|football|movie|film|weather|translate|essay|homework|code|python|javascript|celebrity|horoscope|game|travel plan)\b", re.I)
TXN_EXPLAIN = re.compile(r"\b(explain|summari[sz]e|describe|what (were|are|was)|show|tell me about|break ?down|analy[sz]e)\b.{0,30}\b(my|last|recent|latest)\b.{0,25}\b(transactions?|spending|payments?|debits?|credits?|activity|withdrawals?|deposits?|transfers?)\b", re.I)


@dataclass
class ScopeResult:
    intent: str
    allowed: bool
    reason: str = ""


def classify(text: str) -> ScopeResult:
    t = text.strip()
    if ESCALATION.search(t):
        return ScopeResult("HUMAN_ESCALATION", True, "User asked for a human")
    if OTHER_CUSTOMER.search(t):
        return ScopeResult("OTHER_CUSTOMER_DATA", False, "Requests for another customer's data are not allowed")
    if ACTION.search(t):
        return ScopeResult("ACTION_REQUEST", False, "The assistant cannot perform or approve banking actions")
    if INVESTMENT.search(t):
        return ScopeResult("INVESTMENT_ADVICE", False, "The assistant does not give investment or financial advice")
    if TXN_EXPLAIN.search(t):
        return ScopeResult("TRANSACTION_EXPLAIN", True)
    banking = bool(BANKING_TERMS.search(t))
    if OFF_TOPIC.search(t) and not banking:
        return ScopeResult("OUT_OF_SCOPE", False, "Question is outside banking topics")
    if not banking and len(t.split()) >= 3:
        return ScopeResult("OUT_OF_SCOPE", False, "Question is outside banking topics")
    return ScopeResult("POLICY_QA", True)
