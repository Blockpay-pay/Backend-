use soroban_sdk::{contracttype, Address, String, Vec};

// Batch status enumeration representing the lifecycle of a payroll batch
#[contracttype]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u32)]
pub enum BatchStatus {
    Created = 1,
    Funded = 2,
    Executed = 3,
    Cancelled = 4,
}

// Recipient payment item with address and amount
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RecipientPayment {
    pub recipient: Address,
    pub amount: i128,
}

// Payroll batch entity containing recipients, escrow status, and execution metadata
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PayrollBatch {
    pub id: u64,
    pub employer: Address,
    pub token: Address,
    pub recipients: Vec<RecipientPayment>,
    pub total_amount: i128,
    pub memo: String,
    pub status: BatchStatus,
    pub created_at: u64,
    pub funded_at: u64,
    pub executed_at: u64,
}

// Storage keys for persistent and instance contract state
#[contracttype]
#[derive(Clone)]
pub enum DataKey {
    Admin,
    BatchCounter,
    Batch(u64),
}
