/**
 * Free-tussle plays (Channel: "You may have 1 of your in-play cards start a
 * tussle for free.").
 *
 * The backend lists the legal tussles on the play action as `tussle_options`
 * (attacker ID -> defender IDs or 'direct_attack') and expects the play's
 * targets as [attacker, defender], or [attacker] for a direct attack.
 */
import type { ValidAction } from '../types/game';

export const DIRECT_ATTACK = 'direct_attack';

/** Play targets for the chosen attacker and tussle target. */
export function freeTussleTargets(attackerId: string, targetId: string): string[] {
  return targetId === DIRECT_ATTACK ? [attackerId] : [attackerId, targetId];
}

/** Attackers that can start a free tussle via this play (empty if not a free-tussle play). */
export function freeTussleAttackers(action: ValidAction): string[] {
  return Object.keys(action.tussle_options ?? {});
}

/**
 * A synthetic tussle action for the attacker's target picker, so the regular
 * tussle modal (including its Direct Attack option) is reused as-is.
 */
export function freeTussleTargetAction(
  play: ValidAction,
  attackerId: string,
  attackerName: string | undefined,
): ValidAction {
  return {
    action_type: 'tussle',
    card_id: attackerId,
    card_name: attackerName,
    cost_charge: 0,
    target_options: play.tussle_options?.[attackerId] ?? [],
    min_targets: 1,
    max_targets: 1,
    description: `Select target for ${attackerName ?? 'your card'} to tussle for free (${play.card_name})`,
  };
}
