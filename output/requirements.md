# Lineout Animator

## Purpose

A tool to create animated aerial views of lineout moves for rugby, allowing coaches and players to see in real time the various movements involved.

## Animation Content

- .gif file
- Header with Formation, Call and Play
- Pitch background with vertical lines representing touch line (solid), 5m line (dashed) and 15m line (dashed)
- Player icons representing positions and orientation of players
  - Jumpers (red)
  - Non jumpers (blue)
  - Opposition (black)
- Player labels for lifters (L), jumpers (J, and trigger jumper J), hooker (2), scrum half (9) and forward receiver or "+1" (R)
- Speech bubbles for giving the call before the lineout, and then any commands during the lineout ("Bang" or "Set")

## Event Sequencing

Each lineout and animation follows a set sequence, with some details varying depending on the specific call or options given:

1. Ball goes out of play with players scattered around the pitch
2. Either the trigger simply calls "Split Hot" or "Squeeze Cold", or the forwards form a huddle and the trigger gives a more specific call (e.g., "Split 20 Cold")
3. Players move into their designated positions based on the formation called (3 jumpers stand off until the hooker has the ball)
4. After a short pause once the hooker has the ball, the trigger jumper joins the line in their designated position (during this walk in, they may call "Bang" to override the call, or else follow the original call)
5. The players then execute the specific movements dictated by the call
6. The hooker throws the ball anticipating the timing of the lifters reaching the jumper and the jumper reaching the top of their jump (indicated by the jumper icon increasing in size)
7. The jumper passes the ball to the 9 (Hot) or comes back to ground to present the ball to the receiver ("+1") (Cold/Flyby)
8. The 9 passes beyond the 15m line (Hot), or the remaining players form a maul (Cold) or the remaining players run a Flyby.

## Definitions

- Scale
  - Pitch markings, from left to right, are the touch line, 5m line, and 15m line. 
  - Show 1.5m of space to the left of the touch line, and 2.5m to the right of the 15m line. (19m total width)
  - The hooker stands on the centre line of the lineout, running perpendicular to the touch line.
  - The attacking team is on the bottom and the defending team on the top, set 1.4m apart on opposite sides of the centre line.
- Formations (see https://eg-playbook.uk/set-piece/lineout/attack/)
  - 5-man Squeeze (lifters just inside the 5m and 15m lines, and 3 jumpers in the middle at 9-11m)
  - 5-man Split (lifters just inside the 5m and 15m lines, 2 forming a pod of 3 at 5-7m, and a 3rd jumper at 14m in front of the back lifter)
  - 7-man Squeeze (the scrum half just inside the 5m line, a 5-man squeeze formation between 6m and 14m, and an additional forward just inside the 15m line)
  - Both 5-man formations can be hot/cold/flyby so the receiver can be a scrum half or a forward. The 7-man version is only cold/flyby and always has a forward in the receiver position.
- Calls (see https://eg-playbook.uk/set-piece/lineout/calls/)
  - Each call will need the movements hard-coded somehow, specifying the sequence of actions and movement patterns.
  - In short, the call is a number or series of numbers that define positions in the lineout [0,1,1-,2+,2,2-,3]
    - 0: frontmost person in the lineout facing the hooker - either the first person in the line, or a jumper behind them who receives the ball _without_ jumping
    - 1: front of the lineout - lifter/jumper/lifter at 5.5-6.5m
    - 1-: front of the lineout, a step further back - lifter/jumper/lifter at 6.5-7.5m
    - 2+: middle of the lineout, a step further forward - lifter/jumper/lifter at 8.5-9.5m
    - 2: middle of the lineout - lifter/jumper/lifter at 9.5-10.5m
    - 2-: middle of the lineout, a step further back - lifter/jumper/lifter at 10.5-11.5m
    - 3: back of the lineout - lifter/jumper/lifter at 13.5-14.5m
    - Two of these combined mean a "dummy" jump at the first position before throwing to the second (e.g. "12" means a dummy jump at 1 and then throwing to a jumper at 2

## Essential Player Movements

- Turn - player will often have to change the direction they are facing, either to move in that direction or to jump/lift. 
- Move forwards - any movement is forwards (in the direction the player is facing) unless otherwise specified. If a player needs to move from A to B, it is assumed that they will have to first turn to face B, and then move in that direction.
- Move backwards - if a player needs to move backwards from A to B while facing away from B (i.e. they are walking backwards), this can be specified.
- Jump - when a player needs to jump, they will slow down their movement left and right and then jump upwards (increasing in size), reaching the peak of their jump after a set period of time (to be defined as a global parameter for easy adjustment).
- Lift - a lifting player starts a certain distance in front or behind the jumper (to be defined as a global parameter for easy adjustment) and moves towards the jumper to assist in the jump (final position relative to the jumper to be defined as another global parameter).
- Sidestep - usually after a dummy jump, or when a teammate needs to move past, a player may need to step to the side, away from the opposition, and then immediately step back into the line.
- Dummy jump - a player will simulate a jump without actually being lifted. This should look similar to a jump, but with only a fraction of the size increase (reflecting a smaller vertical movement compared to a real jump). This may optionally include a sidestep (for example, a "Squeeze 12" would see the front jumper dummy jump and sidestep, allowing the front lifter to run past them towards the middle of the lineout)


## Global Parameters

- Jump duration
- Lifter initial distance from jumper
- Lifter final position distance from jumper
- Sidestep distance
- Dummy jump vertical movement fraction
- Speech bubble display duration
- Movement maximum speed
- Backward movement speed
- Turn duration
- Ball minimum speed
- Ball maximum speed
- Trigger pause duration
- Trigger walk-in distance
- Sidestep distance
- Sidestep speed

## Open questions

- How can I flexibly define lineout positions and movements for different scenarios?
- What is the best way to represent and animate player movements and interactions within the lineout?
- How can I incorporate additional rules and movement patterns as I think of them?
- How best to define and visualise realistic defensive movements in response to the attacking lineout movements? (Defensive movements are described at https://eg-playbook.uk/set-piece/lineout/defence/)

## Additional information and reference images

- [EG Playbook Lineout Defence](https://eg-playbook.uk/set-piece/lineout/defence/)
- [EG Playbook Lineout Attacking System](https://eg-playbook.uk/set-piece/lineout/attack/)
- [EG Playbook Lineout Calls](https://eg-playbook.uk/set-piece/lineout/calls/)

