import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Cpu,
  Database,
  Sliders,
  Users,
  CheckCircle2,
  Info,
  AlertCircle,
  ArrowRight
} from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { UserRole } from '../types';

export const SettingsPage: React.FC = () => {
  const navigate = useNavigate();
  const [settingsStatus, setSettingsStatus] = useState<any | null>(null);
  const [demoUsers, setDemoUsers] = useState<any[]>([]);
  const [weights, setWeights] = useState({
    severity: 0.35,
    exposure: 0.25,
    criticality: 0.20,
    hazard: 0.10,
    time_unresolved: 0.10
  });
  const [savingWeights, setSavingWeights] = useState(false);
  const [weightMsg, setWeightMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [aiTestMsg, setAiTestMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [testingAi, setTestingAi] = useState(false);
  const [purgingDemo, setPurgingDemo] = useState(false);
  const [purgeMsg, setPurgeMsg] = useState<string | null>(null);
  const { role, isDemoMode, switchDemoRole } = useAuth();

  const loadSettings = () => {
    Promise.all([api.getSettingsStatus(), api.getDemoUsers()])
      .then(([s, u]) => {
        setSettingsStatus(s);
        setDemoUsers(u);
        if (s?.risk_weights) {
          setWeights({
            severity: s.risk_weights.severity,
            exposure: s.risk_weights.exposure,
            criticality: s.risk_weights.criticality,
            hazard: s.risk_weights.hazard,
            time_unresolved: s.risk_weights.time_unresolved
          });
        }
      })
      .catch(err => console.error('Failed to load settings:', err));
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleTestOpenAI = async () => {
    setTestingAi(true);
    setAiTestMsg(null);
    try {
      const res = await api.testOpenAI();
      setAiTestMsg({ type: res.ok ? 'ok' : 'err', text: res.detail });
    } catch (err: any) {
      setAiTestMsg({ type: 'err', text: err.message || 'OpenAI test failed.' });
    } finally {
      setTestingAi(false);
    }
  };

  const handlePurgeDemo = async () => {
    setPurgingDemo(true);
    setPurgeMsg(null);
    try {
      const res = await api.purgeDemoData();
      setPurgeMsg(`Removed ${res.removed_demo_incidents} synthetic demo incident(s). Real-world incidents preserved.`);
      loadSettings();
    } catch (err: any) {
      setPurgeMsg(err.message || 'Failed to purge synthetic demo data.');
    } finally {
      setPurgingDemo(false);
    }
  };

  const weightSum = Number(
    (weights.severity + weights.exposure + weights.criticality + weights.hazard + weights.time_unresolved).toFixed(2)
  );

  const handleSaveWeights = async (e: React.FormEvent) => {
    e.preventDefault();
    if (Math.abs(weightSum - 1.0) > 0.02) {
      setWeightMsg({ type: 'err', text: `Weights must sum to 1.00 (currently ${weightSum.toFixed(2)}).` });
      return;
    }
    setSavingWeights(true);
    setWeightMsg(null);
    try {
      const res = await api.updateRiskWeights({ ...weights, recalculate_open: true });
      setWeightMsg({
        type: 'ok',
        text: `Updated risk weights and recalculated ${res.recalculated} open incident priority score(s).`
      });
    } catch (err: any) {
      setWeightMsg({ type: 'err', text: err.message || 'Failed to update risk weights.' });
    } finally {
      setSavingWeights(false);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-[#263746] tracking-tight">System Settings &amp; Configuration</h1>
          <p className="text-xs sm:text-sm text-[#5A6B7C] mt-1">
            Inspect active computer vision runtimes, database persistence, configurable risk weights, and role accounts.
          </p>
        </div>
        {role === 'admin' && (
          <button
            onClick={() => navigate('/users')}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#167C80] hover:bg-[#116265] text-white text-xs font-semibold transition self-start sm:self-auto"
          >
            <Users className="w-4 h-4" />
            <span>Manage Team Members</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Card 1: Vision & Model Runtime */}
        <div className="bg-white rounded-xl border border-[#DDE4EC] p-5 space-y-4 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="w-5 h-5 text-[#3979B7]" />
              <h2 className="text-sm font-semibold text-[#263746]">Road Damage Analysis Runtime</h2>
            </div>
            {settingsStatus?.onnx_model_benchmark?.available && (
              <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded bg-teal-50 text-[#167C80] border border-teal-200">
                v{settingsStatus.onnx_model_benchmark.model_version || '4.0.0'} &middot; {settingsStatus.onnx_model_benchmark.backbone || 'MobileNetV3-Large'}
              </span>
            )}
          </div>
          <div className="space-y-2.5 text-xs">
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Primary Kaggle-Trained ONNX Model:</span>
              {settingsStatus?.onnx_model_benchmark?.available ? (
                <span className="text-[#39866A] font-semibold flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {settingsStatus.onnx_model_benchmark.model_name} ({settingsStatus.onnx_model_benchmark.onnx_size_mb} MB)
                </span>
              ) : (
                <span className="text-[#D99A32] font-medium">CV Pixel Fallback</span>
              )}
            </div>
            {settingsStatus?.onnx_model_benchmark?.validation_metrics && (
              <>
                <div className="grid grid-cols-4 gap-2 text-[11px]">
                  <div className="bg-[#F6F8FA] p-2 rounded border border-[#DDE4EC] text-center">
                    <span className="text-[#5A6B7C] block">Val Acc</span>
                    <strong className="font-mono text-[#263746]">
                      {(settingsStatus.onnx_model_benchmark.validation_metrics.accuracy * 100).toFixed(1)}%
                    </strong>
                  </div>
                  <div className="bg-[#F6F8FA] p-2 rounded border border-[#DDE4EC] text-center">
                    <span className="text-[#5A6B7C] block">Weighted F1</span>
                    <strong className="font-mono text-[#263746]">
                      {settingsStatus.onnx_model_benchmark.validation_metrics.weighted_f1_score ??
                        settingsStatus.onnx_model_benchmark.validation_metrics.f1_score}
                    </strong>
                  </div>
                  <div className="bg-[#F6F8FA] p-2 rounded border border-[#DDE4EC] text-center">
                    <span className="text-[#5A6B7C] block">ROC-AUC</span>
                    <strong className="font-mono text-[#263746]">
                      {settingsStatus.onnx_model_benchmark.validation_metrics.roc_auc}
                    </strong>
                  </div>
                  <div className="bg-[#F6F8FA] p-2 rounded border border-[#DDE4EC] text-center">
                    <span className="text-[#5A6B7C] block">CPU Speed</span>
                    <strong className="font-mono text-[#167C80]">
                      {settingsStatus.onnx_model_benchmark.cpu_inference_ms_avg} ms
                    </strong>
                  </div>
                </div>

                {settingsStatus.onnx_model_benchmark.validation_metrics.per_class && (
                  <div className="p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC] space-y-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-[#263746]">
                        {settingsStatus.onnx_model_benchmark.classes?.length || 5}-Class Zero-Leakage Validation Performance
                      </span>
                      <span className="font-mono text-[#5A6B7C]">
                        {settingsStatus.onnx_model_benchmark.train_samples} train / {settingsStatus.onnx_model_benchmark.val_samples} val
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                      {Object.entries(settingsStatus.onnx_model_benchmark.validation_metrics.per_class).map(
                        ([clsName, m]: [string, any]) => (
                          <div key={clsName} className="bg-white px-2.5 py-1.5 rounded border border-[#DDE4EC] flex items-center justify-between">
                            <span className="capitalize font-medium text-[#263746]">{clsName.replace(/_/g, ' ')}</span>
                            <span className="font-mono text-[10px] text-[#167C80] font-semibold">
                              R:{Math.round((m.recall || 0) * 100)}% &middot; F1:{m.f1_score}
                            </span>
                          </div>
                        )
                      )}
                    </div>
                    {settingsStatus.onnx_model_benchmark.dataset_counts && (
                      <div className="flex flex-wrap gap-1.5 pt-0.5 text-[10px] text-[#5A6B7C]">
                        <span className="px-2 py-0.5 rounded bg-white border border-[#DDE4EC]">
                          Unique Scenes: <strong className="text-[#263746]">{settingsStatus.onnx_model_benchmark.dataset_counts.unique_groups_total}</strong>
                        </span>
                        <span className="px-2 py-0.5 rounded bg-white border border-[#DDE4EC]">
                          Artifacts Filtered: <strong className="text-[#263746]">{settingsStatus.onnx_model_benchmark.dataset_counts.cutouts_or_corrupt_rejected}</strong>
                        </span>
                        <span className="px-2 py-0.5 rounded bg-white border border-[#DDE4EC]">
                          Road p02 Sim: <strong className="text-[#263746]">{settingsStatus.onnx_model_benchmark.ood_road_sim_p02}</strong>
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Optional Cloud LLM (OpenAI / Gemini):</span>
              {settingsStatus?.openai_api_configured ? (
                <span className="text-[#39866A] font-semibold">OpenAI ({settingsStatus?.openai_model})</span>
              ) : (
                <span className="text-[#5A6B7C] font-medium">Disabled (Local ONNX v{settingsStatus?.onnx_model_benchmark?.model_version || '3.0.0'} primary)</span>
              )}
            </div>
            {['admin', 'operator'].includes(role) && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={handleTestOpenAI}
                  disabled={testingAi}
                  className="px-3 py-1.5 rounded-lg bg-[#172B3A] hover:bg-[#263746] disabled:opacity-60 text-white text-xs font-semibold transition"
                >
                  {testingAi ? 'Testing OpenAI Key...' : 'Test OpenAI Connection'}
                </button>
                {aiTestMsg && (
                  <span className={`text-[11px] font-medium ${aiTestMsg.type === 'ok' ? 'text-[#39866A]' : 'text-[#DC4C4C]'}`}>
                    {aiTestMsg.text}
                  </span>
                )}
              </div>
            )}
            <p className="text-[11px] text-[#5A6B7C] leading-relaxed">
              Every uploaded photograph runs local Pillow edge/sharpness metrics plus the 4-class Kaggle-trained MobileNetV3-Large ONNX engine (dual-centroid non-road segregation, pothole &amp; crack/damage localization, and optional cloud Vision enrichment).
            </p>
          </div>
        </div>

        {/* Card 2: Database & GIS Storage + Real-World Dataset Controls */}
        <div className="bg-white rounded-xl border border-[#DDE4EC] p-5 space-y-4 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Database className="w-5 h-5 text-[#167C80]" />
              <h2 className="text-sm font-semibold text-[#263746]">Database, GIS &amp; Dataset Mode</h2>
            </div>
            <span className={`text-[10px] font-semibold px-2 py-0.5 rounded border ${
              settingsStatus?.seed_demo_data
                ? 'bg-amber-50 text-[#9A6700] border-amber-200'
                : 'bg-emerald-50 text-[#39866A] border-emerald-200'
            }`}>
              {settingsStatus?.seed_demo_data ? 'Demo Seed Enabled' : 'Real-World Data Mode'}
            </span>
          </div>
          <div className="space-y-2.5 text-xs">
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Database Engine:</span>
              <span className="font-semibold text-[#263746]">
                {settingsStatus?.database_backend || 'SQLite'}
              </span>
            </div>
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Active Incidents (Real vs Demo):</span>
              <span className="font-mono font-semibold text-[#263746]">
                {settingsStatus?.real_incidents ?? 0} real / {settingsStatus?.synthetic_demo_incidents ?? 0} demo
              </span>
            </div>
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Registered Platform Accounts:</span>
              <span className="font-mono font-semibold text-[#167C80]">
                {settingsStatus?.registered_users ?? demoUsers.length} users
              </span>
            </div>
            <div className="flex justify-between items-center p-2.5 rounded-lg bg-[#F6F8FA] border border-[#DDE4EC]">
              <span className="text-[#5A6B7C]">Reverse Geocoder:</span>
              <span className="text-[#263746]">OpenStreetMap Nominatim</span>
            </div>
            {['admin', 'operator'].includes(role) && (settingsStatus?.synthetic_demo_incidents ?? 0) > 0 && (
              <div className="pt-1 space-y-1.5">
                <button
                  type="button"
                  onClick={handlePurgeDemo}
                  disabled={purgingDemo}
                  className="px-3 py-1.5 rounded-lg bg-red-50 hover:bg-red-100 text-[#DC4C4C] border border-red-200 text-xs font-semibold transition"
                >
                  {purgingDemo ? 'Removing Demo Data...' : 'Purge Synthetic Demo Incidents'}
                </button>
                {purgeMsg && <p className="text-[11px] text-[#39866A] font-medium">{purgeMsg}</p>}
              </div>
            )}
          </div>
        </div>

        {/* Card 3: Configurable Risk Weights */}
        <form onSubmit={handleSaveWeights} className="bg-white rounded-xl border border-[#DDE4EC] p-5 space-y-4 md:col-span-2 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sliders className="w-5 h-5 text-[#D99A32]" />
              <h2 className="text-sm font-semibold text-[#263746]">Configurable Risk Prioritization Weights</h2>
            </div>
            <span className={`text-xs px-2.5 py-0.5 rounded font-mono border ${
              Math.abs(weightSum - 1.0) <= 0.02
                ? 'bg-emerald-50 text-[#39866A] border-emerald-200'
                : 'bg-red-50 text-[#DC4C4C] border-red-200'
            }`}>
              Sum: {weightSum.toFixed(2)} (Target: 1.00)
            </span>
          </div>

          {weightMsg && (
            <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${
              weightMsg.type === 'ok'
                ? 'bg-emerald-50 border-emerald-200 text-[#39866A]'
                : 'bg-red-50 border-red-200 text-[#DC4C4C]'
            }`}>
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>{weightMsg.text}</span>
            </div>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
            {[
              { key: 'severity', label: 'Severity' },
              { key: 'exposure', label: 'Road Exposure' },
              { key: 'criticality', label: 'Criticality' },
              { key: 'hazard', label: 'Hazard' },
              { key: 'time_unresolved', label: 'Time Unresolved' }
            ].map((item) => (
              <div key={item.key} className="bg-[#F6F8FA] p-3 rounded-lg border border-[#DDE4EC] space-y-1.5">
                <label className="text-[#5A6B7C] uppercase text-[10px] font-semibold block">{item.label}</label>
                <input
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  disabled={!['admin', 'operator'].includes(role)}
                  value={(weights as any)[item.key]}
                  onChange={(e) => setWeights({ ...weights, [item.key]: Number(e.target.value) })}
                  className="w-full bg-white border border-[#DDE4EC] rounded px-2.5 py-1.5 font-mono text-sm font-bold text-[#263746]"
                />
              </div>
            ))}
          </div>

          {['admin', 'operator'].includes(role) && (
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={savingWeights}
                className="px-4 py-2 rounded-lg bg-[#167C80] hover:bg-[#116265] text-white text-xs font-semibold transition"
              >
                {savingWeights ? 'Recalculating...' : 'Apply Weights & Recalculate Open Queue'}
              </button>
            </div>
          )}
        </form>

        {/* Card 4: Role Profiles */}
        <div className="bg-white rounded-xl border border-[#DDE4EC] p-5 space-y-4 md:col-span-2 shadow-sm">
          <div className="flex items-center gap-2">
            <Users className="w-5 h-5 text-[#167C80]" />
            <h2 className="text-sm font-semibold text-[#263746]">Role-Based Access Profiles</h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            {demoUsers.slice(0, 8).map((u) => {
              const isActive = role === u.role;
              return (
                <div
                  key={u.id}
                  className={`p-3.5 rounded-xl border flex flex-col justify-between transition ${
                    isActive ? 'bg-teal-50/70 border-[#167C80]' : 'bg-[#F6F8FA] border-[#DDE4EC]'
                  }`}
                >
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-[#263746] capitalize">{u.role.replace(/_/g, ' ')}</span>
                      {isActive && (
                        <span className="text-[10px] uppercase font-bold text-[#167C80] bg-white border border-teal-200 px-1.5 py-0.5 rounded">
                          Active
                        </span>
                      )}
                    </div>
                    <p className="text-[#263746] font-medium truncate">{u.full_name}</p>
                    <p className="text-[11px] text-[#5A6B7C] font-mono truncate">{u.email}</p>
                  </div>

                  {isDemoMode && ['citizen', 'field_inspector', 'operator', 'admin'].includes(u.role) && (
                    <button
                      onClick={() => switchDemoRole(u.role as UserRole)}
                      disabled={isActive}
                      className={`mt-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                        isActive
                          ? 'bg-white text-[#5A6B7C] border border-[#DDE4EC] cursor-default'
                          : 'bg-[#167C80] hover:bg-[#116265] text-white'
                      }`}
                    >
                      {isActive ? 'Active View' : 'Switch Role'}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
