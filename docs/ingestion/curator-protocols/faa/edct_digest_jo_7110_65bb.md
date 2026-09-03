# Curation Digest — FAA Order JO 7110.65BB (EDCT Mentions)

This document contains the complete list of all 11 consolidated semantic chunks mentioning Expect/Estimated Departure Clearance Time (EDCT) in **FAA Order JO 7110.65BB (Air Traffic Control, Effective February 20, 2025)**. This curated list acts as training data for our semantic extraction agent and reference text for human-in-the-loop audit verification.

---

## Acronym Index

### 1. Page 33, Line 28
* **Context:**
  ```text
  EA . . . . . . . . 	Electronic Attack
  EAS . . . . . . . 	En Route Automation System
  EDCT . . . . . . 	Expect Departure Clearance Time
  EDST . . . . . . 	En Route Decision Support Tool
  EFC . . . . . . . 	Expect further clearance
  ```
* **Semantic Note:** Defines the official expansion of the acronym `EDCT` as **Expect Departure Clearance Time** (contrasting with "Estimated" used in some legacy or vendor documentation).

---

## Part 1: Operational Flow Constraints

### 2. Page 183, Line 9
* **Context:**
  ```text
  NOTE−
  In no case should a takeoff clearance be canceled after an aircraft has started its takeoff roll solely for the purpose of meeting
  traffic management requirements/EDCT.
  PHRASEOLOGY−
  CANCEL TAKEOFF CLEARANCE (reason).
  ```
* **Semantic Note:** Establishes a safety priority override: safety of takeoff roll supersedes the traffic management program slot adherence.

---

## Part 2: Departure Sequencing and Slot Compliance

### 3. Page 232, Line 7
* **Context:**
  ```text
  d. When expect departure clearance times (EDCT) are assigned through traffic management programs,
  excluding overriding call for release (CFR) operations as described in subparagraph e, the departure terminal
  must, to the extent possible, plan ground movement of aircraft destined to the affected airport(s) so that flights
  are sequenced to depart no earlier than 5 minutes before, and no later than 5 minutes after the EDCT. Do not
  release aircraft on their assigned EDCT if a ground stop (GS) applicable to that aircraft is in effect, unless
  approval has been received from the originator of the GS.
  ```
* **Semantic Note:** Defines the active departure window of **-5 minutes to +5 minutes** relative to the assigned EDCT. Establishes that Ground Stops (GS) override assigned EDCT release windows unless explicit approval is obtained from the GS originator.

### 4. Page 232, Line 13
* **Context:**
  ```text
  1. If an aircraft has begun to taxi or requests taxi in a manner consistent with meeting the EDCT, the aircraft
  must be released. Additional coordination is not required.
  2. If an aircraft requests taxi or clearance for departure inconsistent with meeting the EDCT window, ask
  the pilot to verify the EDCT.
  (a) If the pilot’s EDCT is the same as the FAA EDCT, the aircraft is released consistent with the EDCT.
  (b) If the pilot’s EDCT is not the same as the FAA EDCT, refer to Trust and Verify note below.
  3. If an aircraft requests taxi too late to meet the EDCT, contact the ATCSCC through the appropriate TMU.
  NOTE−
  (Trust & Verify) EDCTs are revised by Air Carriers and Traffic Management for changing conditions en route or at affected
  airport(s). Terminal controllers’ use of aircraft reported EDCT for departure sequencing should be verified with the
  appropriate TMU prior to departure if this can be accomplished without the aircraft incurring delay beyond the EDCT
  reported by the aircraft. The preferred method for verification is the Flight Schedule Monitor (FSM). If the EDCT cannot
  be verified without incurring additional delay, the aircraft should be released based on the pilot reported EDCT. The aircraft
  operator is responsible for operating in a manner consistent to meet the EDCT.
  ```
* **Semantic Note:** Establishes the operational verification protocol: taxi requests consistent with the EDCT must be released immediately without TMU coordination. If the request is inconsistent or too late, controllers must ask the pilot to verify the EDCT; if pilot and FAA EDCTs differ, verify with the TMU via the Flight Schedule Monitor (FSM) if it does not introduce further delay, otherwise release based on pilot-reported EDCT. Mandates ATCSCC notification via the TMU if taxi is requested too late.

### 5. Page 232, Line 25
* **Context:**
  ```text
  e. Call for Release (CFR). When CFR is in effect, release aircraft so they are airborne within a window that
  ```
* **Semantic Note:** Introduces the Call for Release (CFR) program, which overrides standard EDCT sequencing rules.

---

## Part 3: Data Link Ingress Verification & Acknowledgment

### 6. Page 550, Line 9
* **Context:**
  ```text
  c. Completion of appropriate coordination for an Unsuccessful Transmission Message (UTM) must be
  acknowledged on the ACL by removing the UTM coding.
  d. Issuance of the Expect Departure Clearance Time (EDCT) to the pilot or other control facility must be
  acknowledged on the DL by removing the EDCT coding.
  e. IAFDOF, UTM, or EDCT coding must be acknowledged only after the appropriate action has been
  completed.
  f. The first sector which displays Embedded Route Text (ERT) coding must issue and send/acknowledge the
  ```
* **Semantic Note:** Establishes standard interface coordination: removes EDCT visual coding once the pilot has acknowledged the assigned departure time. Requires controllers to defer visual acknowledgment on data link displays until after the actual coordination/action is fully completed.

---

## Part 4: Glossary Definitions and Program Types

### 7. Page 589, Line 39
* **Context:**
  ```text
  AIRSPACE FLOW PROGRAM (AFP)− AFP is a Traffic Management (TM) process administered by the Air
  Traffic Control System Command Center (ATCSCC) where aircraft are assigned an Expect Departure Clearance
  Time (EDCT) in order to manage capacity and demand for a specific area of the National Airspace System
  (NAS). The purpose of the program is to mitigate the effects of en route constraints. It is a flexible program and
  may be implemented in various forms depending upon the needs of the air traffic system.
  ```
* **Semantic Note:** Connects EDCT to Airspace Flow Programs (AFP) as the key mechanism to regulate traffic demand through congested en route constraint points.

### 8. Page 614, Line 23
* **Context:**
  ```text
  CT MESSAGE− An EDCT time generated by the ATCSCC to regulate traffic at arrival airports. Normally, a
  CT message is automatically transferred from the traffic management system computer to the NAS en route
  computer and appears as an EDCT. In the event of a communication failure between the traffic management
  system computer and the NAS, the CT message can be manually entered by the TMC at the en route facility.
  ```
* **Semantic Note:** Explains that a CT Message is the electronic data transmission container carrying the assigned EDCT from traffic management system computers to the en route NAS host. In the event of interface system communication failures, the CT message can be manually entered by the TMC at the en route facility.

### 9. Page 621, Line 5
* **Context:**
  ```text
  EAS−
  (See EN ROUTE AUTOMATION SYSTEM.)
  EDCT−
  (See EXPECT DEPARTURE CLEARANCE TIME.)
  EDST−
  ```
* **Semantic Note:** Formal acronym dictionary pointer mapping the abbreviation `EDCT` directly to the glossary term `EXPECT DEPARTURE CLEARANCE TIME`.

### 10. Page 623, Line 23
* **Context:**
  ```text
  EXPECT DEPARTURE CLEARANCE TIME (EDCT)− The runway release time assigned to an aircraft in a
  traffic management program and shown on the flight progress strip as an EDCT.
  (See GROUND DELAY PROGRAM.)
  ```
* **Semantic Note:** Defines Expect Departure Clearance Time (EDCT) as the official runway release time assigned to an aircraft in a traffic management program (such as a Ground Delay Program), shown on physical or electronic flight progress strips.

### 11. Page 701, Line 22
* **Context:**
  ```text
  STAGING/QUEUING− The placement, integration, and segregation of departure aircraft in designated
  movement areas of an airport by departure fix, EDCT, and/or restriction.
  ```
* **Semantic Note:** Mentions EDCT as a scheduling parameter for staging and sequencing departures on the airfield taxipaths.
