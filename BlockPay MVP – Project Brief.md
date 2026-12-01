# **BlockPay MVP – Project Brief**

## **Overview**

**BlockPay** is a payroll and invoicing platform that helps businesses manage and pay distributed teams, freelancers, and contractors using **USDC on Stellar**.

Businesses should be able to add recipients, create payroll runs and invoices, approve payments, and settle them directly to recipients' non-custodial Stellar wallets.

The MVP also introduces a **Soroban payroll contract** that allows businesses to create and execute payroll batches containing multiple recipients.

### **Sprint Goal**

BlockPay should have a working Stellar Testnet MVP where businesses can:

* Connect a non-custodial Stellar wallet  
* Add employees, contractors, or freelancers  
* Store recipient Stellar wallet addresses  
* Create payroll runs  
* Create invoices  
* Assign USDC payment amounts  
* Create payroll batches with multiple recipients  
* Approve and execute payroll payments  
* Send USDC directly to recipient wallets  
* Track payroll and invoice payment status  
* View Stellar transaction hashes for completed payments

# **Core Features**

## **1\. Business Dashboard**

Businesses should have a central dashboard for managing payroll, invoices, recipients, and payments.

The dashboard should provide visibility into:

* Team members/contractors  
* Payroll runs  
* Invoices  
* Payment status  
* Recent transactions  
* Completed payouts

# **2\. Team & Recipient Management**

Businesses should be able to add and manage people they need to pay.

Each recipient should include:

* Name  
* Role/type where applicable  
* Stellar wallet address  
* Payment information

Recipients can include employees, freelancers, and contractors.

# **3\. Payroll Creation**

Businesses should be able to create a payroll run containing one or multiple recipients.

The payroll flow should allow the business to:

* Create a payroll run  
* Select recipients  
* Assign USDC amounts  
* Review the total payroll amount  
* Approve the payroll  
* Execute payment

The payroll should have a clear status throughout the process.

# **4\. Soroban Payroll Batch**

Payroll batches should be managed through a **Soroban smart contract on Stellar Testnet**.

A business should be able to define:

* Multiple recipients  
* Recipient wallet addresses  
* Individual payment amounts  
* Total batch amount

The business should then be able to fund/authorize and execute the approved payroll batch.

The Soroban contract should handle the defined batch execution and make the resulting payments verifiable on-chain.

# **5\. USDC Payroll Settlement**

Payroll payments should be settled using **USDC on Stellar Testnet**.

The payment flow should be:

1. Business creates payroll  
2. Recipients and amounts are added  
3. Business reviews payroll  
4. Business approves/authorizes the payroll  
5. Payroll batch is executed  
6. Recipients receive USDC  
7. BlockPay records payment status and transaction information

Recipients should receive funds directly into their non-custodial Stellar wallets.

# **6\. Invoice Creation**

Businesses should also be able to create invoices within BlockPay.

The invoice experience should capture the necessary payment information, including:

* Recipient  
* Invoice details  
* USDC amount  
* Payment status

Invoices should be manageable alongside payroll from the business dashboard.

# **7\. Non-Custodial Wallet Integration**

Businesses should be able to connect a Stellar Testnet wallet to authorize payments.

The wallet integration should support:

* Wallet connection  
* Transaction signing  
* USDC payments  
* Soroban contract interactions

BlockPay should not take custody of users' wallets or funds.

# **8\. Payment & Payroll Status**

The application should clearly display the status of payroll runs and payments.

A simple payroll lifecycle could be:

**DRAFT → READY → APPROVED → PROCESSING → COMPLETED**

The exact states can be refined by the development team.

For completed payments, BlockPay should display the associated Stellar transaction information.

# **9\. Transaction Tracking & Reconciliation**

BlockPay should automatically track executed payments and associate them with the correct payroll or invoice.

The system should record:

* Recipient  
* Amount  
* Payment status  
* Stellar transaction hash  
* Associated payroll/invoice

This gives businesses a clear record of what was paid and provides on-chain proof for reconciliation.

# **Key Screens for Design**

The design team should focus on:

1. **Business Dashboard**  
2. **Wallet Connection**  
3. **Team / Recipient List**  
4. **Add Recipient**  
5. **Recipient Details**  
6. **Payroll List**  
7. **Create Payroll**  
8. **Payroll Review / Approval**  
9. **Payroll Execution**  
10. **Payroll Details / Status**  
11. **Create Invoice**  
12. **Invoice Details**  
13. **Transaction / Payment Details**

The experience should feel like a **business payroll product**, with Stellar working primarily as the payment and settlement infrastructure in the background.

# **Technical Requirements**

### **Network**

* Stellar Testnet  
* Soroban smart contracts

### **Asset**

* USDC on Stellar Testnet

### **Wallet**

* Non-custodial Stellar wallet connection  
* User-controlled transaction signing

### **Soroban Payroll Contract**

The contract should support:

* Payroll batch creation  
* Multiple recipients  
* Individual payment amounts  
* Payroll authorization/funding  
* Batch execution  
* On-chain transaction records

### **Payroll & Invoice System**

The application should support:

* Recipient management  
* Payroll creation  
* Invoice creation  
* USDC amounts  
* Payment statuses  
* Payroll-to-transaction mapping  
* Invoice-to-transaction mapping

### **Transaction Monitoring**

BlockPay should:

* Monitor submitted transactions  
* Track payment status  
* Associate transactions with payroll/invoices  
* Store transaction hashes  
* Display transaction information for reconciliation

# **Definition of Done**

The MVP is complete when:

- [ ] A business can connect a non-custodial Stellar wallet  
- [ ] A business can add team members, freelancers, or contractors and their Stellar wallets  
- [ ] A business can create a payroll run  
- [ ] A payroll can contain multiple recipients and USDC amounts  
- [ ] A business can review and approve a payroll batch  
- [ ] A Soroban contract can create and execute the payroll batch  
- [ ] Recipients receive USDC directly in their Stellar Testnet wallets  
- [ ] A business can create and manage invoices  
- [ ] BlockPay records payment status for payroll and invoices  
- [ ] Completed payments display their Stellar transaction hashes  
- [ ] Payroll transactions can be independently verified on Stellar Testnet

# **Final Product Goal**

**BlockPay should make paying distributed teams with USDC feel like using a simple business payroll platform.**

The core payroll experience should be:

> **Add your team. Create payroll. Review the batch. Approve payment. Pay everyone. Verify on-chain.**

