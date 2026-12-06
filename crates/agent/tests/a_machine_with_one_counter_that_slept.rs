//! A machine that sleeps on a platform with only one counter.
//!
//! Windows and Linux keep a counter that runs through a sleep beside one that stops, and the agent
//! compares the two. Anything else gives it one counter, so all the agent sees after a sleep is the
//! system clock jumping against it, which is what a clock being set looks like as well. It cannot
//! say which of the two happened and does not try.
//!
//! What it must not do is read the jump as a step and carry on with what it measured before it. The
//! counter the model stamps from stopped while the machine was away, so a sample taken before the
//! sleep was never aged over it, and an interval built from those samples after waking is out by
//! however long the machine slept. Until this was put right the first round after waking did exactly
//! that and went valid on it.
//!
//! Each test here takes a reading after the first round that follows the sleep, and holds it to the
//! one thing a reading has to do: either refuse, or contain the time it was taken at.

use std::sync::atomic::{AtomicI64, Ordering};
use std::sync::Arc;

use timewitness_agent::resident::{Resident, Surroundings};
use timewitness_clock::monotonic::{MonotonicClock, TestClock};
use timewitness_clock::Policy;
use timewitness_core::time::{Nanos, NANOS_PER_MILLI, NANOS_PER_SEC};
use timewitness_core::{
    LeapIndicator, MonotonicNanos, Operator, Refusal, SmearPolicy, SourceId, SourceKind, Stamp,
    Timescale, UnixNanos, Validity,
};
use timewitness_platform::Marks;
use timewitness_sources::Exchange;

/// Where the fabricated machine starts on UTC.
const ANCHOR: Nanos = 1_757_000_000 * NANOS_PER_SEC;
/// Where its counter starts. Not zero, so an error that treats the origin as the epoch shows.
const MONO_ORIGIN: u64 = 900_000_000_000;
/// How long the machine is away. Ten minutes, which is a lid closed over a coffee.
const AWAY: Nanos = 600 * NANOS_PER_SEC;

/// A machine with one counter, whose sleeping a test writes.
#[derive(Clone)]
struct OneCounter {
    slept: Arc<AtomicI64>,
}

impl OneCounter {
    fn awake() -> Self {
        Self {
            slept: Arc::new(AtomicI64::new(0)),
        }
    }

    fn sleep_for(&self, nanos: Nanos) {
        self.slept.fetch_add(
            i64::try_from(nanos).expect("a test sleeps for less than an age"),
            Ordering::SeqCst,
        );
    }

    fn slept(&self) -> Nanos {
        Nanos::from(self.slept.load(Ordering::SeqCst))
    }

    /// What UTC really is when the counter reads `at`.
    fn utc_at(&self, at: MonotonicNanos) -> Nanos {
        ANCHOR + Nanos::from(at.as_nanos() - MONO_ORIGIN) + self.slept()
    }
}

impl Surroundings for OneCounter {
    fn marks(&mut self, monotonic: MonotonicNanos) -> Marks {
        // The system clock carries on through a sleep and the counter does not. There is no pair of
        // counters to say which of the two moved, which is the whole of what makes this platform
        // different.
        Marks {
            wall: UnixNanos(self.utc_at(monotonic)),
            monotonic,
            elapsed: None,
        }
    }
}

struct Handle(Arc<TestClock>);

impl MonotonicClock for Handle {
    fn now(&self) -> MonotonicNanos {
        self.0.now()
    }
}

/// One honest source's answer on a symmetric path, telling the truth about the machine as it is.
///
/// `ahead` is how far UTC is ahead of the agent's own projection when the request goes out, which
/// is nothing before the sleep and the length of the sleep after it. `lean` moves each source a
/// little so no interval swallows another whole.
fn honest(id: &str, at: MonotonicNanos, ahead: Nanos, lean: Nanos, round_trip: Nanos) -> Exchange {
    let projected_t1 = ANCHOR + Nanos::from(at.as_nanos() - MONO_ORIGIN);
    let arrived = UnixNanos(projected_t1 + ahead + lean + round_trip / 2);
    Exchange {
        source: SourceId::new(id.to_string()),
        operator: Operator::new(id.to_string()),
        kind: SourceKind::Ntp,
        t2: arrived,
        t3: arrived,
        mono_t1: at,
        mono_t4: at.advanced(round_trip),
        root_delay: 0,
        root_dispersion: NANOS_PER_MILLI,
        timescale: Timescale::Utc,
        smear: SmearPolicy::None,
        leap: LeapIndicator::None,
        attestation: None,
    }
}

/// Four sources at four operators, which is what the shipped policy needs before it will sign.
fn a_round(at: MonotonicNanos, ahead: Nanos, round_trip: Nanos) -> Vec<Exchange> {
    [
        ("alpha", 0),
        ("bravo", 2 * NANOS_PER_MILLI),
        ("charlie", -2 * NANOS_PER_MILLI),
        ("delta", 4 * NANOS_PER_MILLI),
    ]
    .iter()
    .map(|(id, lean)| honest(id, at, ahead, *lean, round_trip))
    .collect()
}

/// A resident agent on a one-counter machine, synchronised over a quick path and then put to sleep.
fn an_agent_that_slept() -> (Resident, Arc<TestClock>, OneCounter) {
    let (resident, clock, machine) = an_agent_awake();
    // Away for ten minutes. The counter the agent stamps from barely moved, which is exactly why the
    // model cannot see this for itself.
    machine.sleep_for(AWAY);
    clock.advance(NANOS_PER_MILLI as u64);
    (resident, clock, machine)
}

/// The same agent before it sleeps.
fn an_agent_awake() -> (Resident, Arc<TestClock>, OneCounter) {
    let clock = Arc::new(TestClock::starting_at(MONO_ORIGIN));
    let machine = OneCounter::awake();
    let mut resident = Resident::new(
        Policy::default(),
        Arc::new(Handle(clock.clone())),
        UnixNanos(ANCHOR),
        0,
        Box::new(machine.clone()),
    );
    for _ in 0..3 {
        let round = a_round(clock.now(), 0, 10 * NANOS_PER_MILLI);
        clock.advance_seconds(1);
        assert!(
            resident.take(&round).is_valid(),
            "the fixture has to give the model something it can stand behind"
        );
    }
    let before = resident
        .read()
        .expect("the model was fine before the sleep");
    assert_contains_the_truth(&before, &machine);
    (resident, clock, machine)
}

/// A reading either refuses, and says the clock jumped, or contains the time it was taken at.
fn refuses_or_holds(read: Result<Stamp, Refusal>, machine: &OneCounter) {
    match read {
        Ok(stamp) => assert_contains_the_truth(&stamp, machine),
        Err(refusal) => assert!(
            matches!(refusal.validity, Validity::SystemClockStepped { .. }),
            "the refusal has to be the jump and not something else: {refusal:?}"
        ),
    }
}

fn assert_contains_the_truth(stamp: &Stamp, machine: &OneCounter) {
    let truth = machine.utc_at(stamp.reading.monotonic);
    assert!(
        stamp.bound.earliest.0 <= truth && truth <= stamp.bound.latest.0,
        "a signed interval has to contain the time it was taken at: it runs from {} to {} and the \
         time was {truth}, which is {:.3} s outside it",
        stamp.bound.earliest.0,
        stamp.bound.latest.0,
        (if truth < stamp.bound.earliest.0 {
            stamp.bound.earliest.0 - truth
        } else {
            truth - stamp.bound.latest.0
        }) as f64
            / NANOS_PER_SEC as f64,
    );
}

#[test]
fn a_first_round_after_waking_that_heard_nobody_does_not_sign_from_before_the_sleep() {
    // The network is usually the last thing to come back after a sleep, so the first round often
    // hears nothing at all. All the model then has is what it measured before it went away.
    let (mut resident, clock, machine) = an_agent_that_slept();

    resident.take(&[]);
    clock.advance(NANOS_PER_MILLI as u64);

    refuses_or_holds(resident.read(), &machine);
}

#[test]
fn a_round_polled_before_the_sleep_and_handed_in_after_it_is_not_used() {
    // A poll runs outside the agent's lock and is handed in when it is done, so the machine can
    // sleep between the two. The round then describes the clock before the sleep and arrives after
    // it, into windows the sleep has just emptied.
    let (mut resident, clock, machine) = an_agent_awake();
    let round = a_round(clock.now(), 0, 10 * NANOS_PER_MILLI);
    clock.advance(20 * NANOS_PER_MILLI as u64);
    machine.sleep_for(AWAY);
    clock.advance(NANOS_PER_MILLI as u64);

    resident.take(&round);
    clock.advance(NANOS_PER_MILLI as u64);
    refuses_or_holds(resident.read(), &machine);
}

#[test]
fn a_round_polled_before_the_sleep_is_not_used_when_a_reading_saw_the_sleep_first() {
    // The same round, with somebody asking for a reading after the machine woke and before the
    // round was handed in. That reading is what sees the jump, so the look the round itself is
    // handed in under sees nothing.
    let (mut resident, clock, machine) = an_agent_awake();
    let round = a_round(clock.now(), 0, 10 * NANOS_PER_MILLI);
    clock.advance(20 * NANOS_PER_MILLI as u64);
    machine.sleep_for(AWAY);
    clock.advance(NANOS_PER_MILLI as u64);

    refuses_or_holds(resident.read(), &machine);
    resident.take(&round);
    clock.advance(NANOS_PER_MILLI as u64);
    refuses_or_holds(resident.read(), &machine);
}

#[test]
fn a_reply_in_flight_across_the_sleep_is_not_used() {
    // The request leaves, the lid closes, and the reply is read after waking. The source answered
    // before the sleep, so it describes the clock as it was, and on a counter that stopped the
    // round trip looks as short as any other.
    let (mut resident, clock, machine) = an_agent_awake();
    let sent = clock.now();
    machine.sleep_for(AWAY);
    clock.advance(10 * NANOS_PER_MILLI as u64);

    resident.take(&a_round(sent, 0, 10 * NANOS_PER_MILLI));
    clock.advance(NANOS_PER_MILLI as u64);
    refuses_or_holds(resident.read(), &machine);
}

#[test]
fn a_first_round_after_waking_is_built_from_what_was_measured_after_it() {
    // The sources do answer, over a slower path than before, which is what a network that has just
    // come back looks like. A sample from before the sleep has the narrower interval, because the
    // counter it is aged over never saw the sleep, so a window that still held one would prefer it.
    //
    // Somebody asks for a reading first, which is what sees the jump. A round polled before any
    // look had seen it is refused whole, because nothing can say which side of the sleep it was
    // measured on, and that costs one poll. This one is polled after.
    let (mut resident, clock, machine) = an_agent_that_slept();
    refuses_or_holds(resident.read(), &machine);
    clock.advance(NANOS_PER_MILLI as u64);

    let round = a_round(clock.now(), AWAY, 40 * NANOS_PER_MILLI);
    clock.advance(100 * NANOS_PER_MILLI as u64);
    let validity = resident.take(&round);
    assert_eq!(
        validity,
        Validity::Valid,
        "four honest sources after waking are enough to measure the clock again"
    );

    let stamp = resident
        .read()
        .expect("once it has measured the clock again it can answer again");
    assert_contains_the_truth(&stamp, &machine);
    assert!(
        resident
            .notes()
            .iter()
            .any(|n| n.contains("no second counter") && n.contains("thrown away")),
        "the agent has to say what it did about the jump: {:?}",
        resident.notes()
    );
}

#[test]
fn a_jump_this_platform_cannot_explain_does_not_claim_a_resume() {
    // Throwing the samples away is what a sleep needs. Saying the machine resumed is a separate
    // claim, and it is one this platform did not measure.
    let (mut resident, clock, _machine) = an_agent_that_slept();
    let before = resident.read();
    assert!(before.is_err(), "the jump refuses: {before:?}");
    let refusal = before.unwrap_err();
    assert!(
        matches!(refusal.validity, Validity::SystemClockStepped { .. }),
        "{refusal:?}"
    );

    let round = a_round(clock.now(), AWAY, 40 * NANOS_PER_MILLI);
    clock.advance(100 * NANOS_PER_MILLI as u64);
    resident.take(&round);
    let stamp = resident.read().expect("measured again");
    assert_eq!(stamp.generations.resume, 0, "nothing measured a resume");
}
