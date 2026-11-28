import { describe, it, expect } from 'vitest';
import type { ValidAction } from '../../types/game';
import { freeTussleAttackers, freeTussleTargetAction, freeTussleTargets } from '../freeTussle';

const channel: ValidAction = {
  action_type: 'play_card',
  card_id: 'channel-1',
  card_name: 'Channel',
  cost_charge: 0,
  target_options: ['plane-1', 'dino-1'],
  min_targets: 0,
  max_targets: 2,
  tussle_options: { 'plane-1': ['direct_attack', 'car-2'], 'dino-1': ['car-2'] },
  description: 'Play Channel',
};

describe('freeTussle', () => {
  it('encodes a direct attack as the attacker alone', () => {
    expect(freeTussleTargets('plane-1', 'direct_attack')).toEqual(['plane-1']);
    expect(freeTussleTargets('dino-1', 'car-2')).toEqual(['dino-1', 'car-2']);
  });

  it('lists attackers only for free-tussle plays', () => {
    expect(freeTussleAttackers(channel)).toEqual(['plane-1', 'dino-1']);
    expect(freeTussleAttackers({ ...channel, tussle_options: undefined })).toEqual([]);
  });

  it('builds a zero-cost tussle picker for one attacker', () => {
    const picker = freeTussleTargetAction(channel, 'plane-1', 'Paper Plane');
    expect(picker.action_type).toBe('tussle');
    expect(picker.card_id).toBe('plane-1');
    expect(picker.cost_charge).toBe(0);
    expect(picker.target_options).toEqual(['direct_attack', 'car-2']);
  });
});
