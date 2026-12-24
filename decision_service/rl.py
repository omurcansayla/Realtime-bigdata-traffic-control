import random
from collections import deque
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from traffic_common import ROOT
from decision_service.policies import observation

N, D, A = 3, 9, 3

def network(inputs, outputs):
    return nn.Sequential(nn.Linear(inputs, 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU(), nn.Linear(64, outputs))

class Mixer(nn.Module):
    def __init__(self):
        super().__init__()
        self.w1 = nn.Linear(N*D, N*32)
        self.b1 = nn.Linear(N*D, 32)
        self.w2 = nn.Linear(N*D, 32)
        self.b2 = network(N*D, 1)

    def forward(self, values, state):
        state = state.reshape(-1,N*D)
        hidden = F.elu(torch.bmm(values.unsqueeze(1), self.w1(state).abs().reshape(-1,N,32))
                       + self.b1(state).unsqueeze(1))
        return (torch.bmm(hidden, self.w2(state).abs().reshape(-1,32,1)).reshape(-1)
                + self.b2(state).squeeze(-1))

class QLearning(nn.Module):
    def __init__(self, algorithm):
        super().__init__()
        self.algorithm = algorithm
        self.agents = nn.ModuleList([network(D,A) for _ in range(N)])
        self.mixer = Mixer() if algorithm == "qmix" else None
        self.target_agents = nn.ModuleList([network(D,A) for _ in range(N)])
        self.target_mixer = Mixer() if self.mixer is not None else None
        self.sync()
        parameters = list(self.agents.parameters())
        if self.mixer is not None:
            parameters += list(self.mixer.parameters())
        self.optimizer = torch.optim.Adam(parameters, lr=0.001)
        self.replay = deque(maxlen=12000)
        self.updates = 0

    def sync(self):
        self.target_agents.load_state_dict(self.agents.state_dict())
        if self.mixer is not None:
            self.target_mixer.load_state_dict(self.mixer.state_dict())

    def q(self, state, target=False):
        agents = self.target_agents if target else self.agents
        return torch.stack([agent(state[:,i]) for i,agent in enumerate(agents)], dim=1)

    @torch.no_grad()
    def act(self, state, epsilon=0):
        actions = self.q(torch.tensor(state).unsqueeze(0))[0].argmax(-1).tolist()
        return [random.randrange(A) if random.random() < epsilon else a for a in actions]

    def learn(self, experience):
        self.replay.append(experience)
        if len(self.replay) < 32:
            return
        batch = list(zip(*random.sample(self.replay,32)))
        state, action, reward, following, done = [torch.as_tensor(np.array(x)) for x in batch]
        values = self.q(state).gather(-1,action.long().unsqueeze(-1)).squeeze(-1)
        with torch.no_grad():
            next_actions = self.q(following).argmax(-1,keepdim=True)
            next_values = self.q(following,True).gather(-1,next_actions).squeeze(-1)
        if self.mixer is None:
            expected = reward + 0.95*(1-done.float().unsqueeze(-1))*next_values
        else:
            values = self.mixer(values,state)
            with torch.no_grad():
                expected = reward.mean(-1) + 0.95*(1-done.float())*self.target_mixer(next_values,following)
        loss = F.smooth_l1_loss(values,expected)
        self.optimizer.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self.parameters(), 10)
        self.optimizer.step()
        self.updates += 1
        if self.updates % 50 == 0:
            self.sync()

class MAPPO(nn.Module):
    def __init__(self):
        super().__init__()
        self.actors = nn.ModuleList([network(D,A) for _ in range(N)])
        self.critic = network(N*D, 1)
        self.optimizer = torch.optim.Adam(self.parameters(),lr=0.0005)

    def distribution(self,state):
        return torch.distributions.Categorical(logits=torch.stack([actor(state[:,i]) for i,actor in enumerate(self.actors)],dim=1))

    @torch.no_grad()
    def act(self,state,training=False):
        state = torch.tensor(state).unsqueeze(0)
        dist = self.distribution(state)
        if not training:
            return dist.probs[0].argmax(-1).tolist()
        action = dist.sample()
        return action[0].tolist(), dist.log_prob(action)[0].numpy(), float(self.critic(state.reshape(-1,N*D)).item())

    def learn(self, rollout):
        states, actions, old_log, values, rewards, done = zip(*rollout)
        advantage = []
        gae = 0
        for i in range(len(rewards)-1,-1,-1):
            next_value = 0 if done[i] or i == len(rewards)-1 else values[i+1]
            delta = rewards[i] + .95*next_value - values[i]
            gae = delta + .95*.95*(1-done[i])*gae
            advantage.insert(0,gae)
        target = torch.tensor(np.array(advantage)+values,dtype=torch.float32)
        advantage = torch.tensor(advantage,dtype=torch.float32)
        advantage = (advantage-advantage.mean())/(advantage.std(unbiased=False)+1e-8)
        states = torch.tensor(np.array(states),dtype=torch.float32)
        actions = torch.tensor(actions)
        old_log = torch.tensor(np.array(old_log))
        for _ in range(4):
            dist = self.distribution(states)
            ratio = (dist.log_prob(actions)-old_log).exp()
            policy_loss = -torch.min(ratio*advantage[:,None],ratio.clamp(.8,1.2)*advantage[:,None]).mean()
            value_loss = F.mse_loss(self.critic(states.reshape(-1,N*D)).squeeze(-1),target)
            loss = policy_loss+.5*value_loss-.01*dist.entropy().mean()
            self.optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.parameters(),.5)
            self.optimizer.step()

def make_model(algorithm):
    return MAPPO() if algorithm == "mappo" else QLearning(algorithm)

def load_policy(algorithm):
    torch.set_num_threads(1)
    model = make_model(algorithm)
    model.load_state_dict(torch.load(ROOT / "models" / f"{algorithm}.pt",map_location="cpu",weights_only=True))
    model.eval()
    return lambda rows,time: model.act(observation(rows))

