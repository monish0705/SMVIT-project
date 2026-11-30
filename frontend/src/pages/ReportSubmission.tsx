import React, { useState, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Camera,
  Upload,
  MapPin,
  X,
  CheckCircle2,
  Info,
  Smartphone,
  ShieldCheck,
  ArrowRight,
  WifiOff,
  Save,
  AlertCircle
} from 'lucide-react';
import { api } from '../services/api';
import { GeoProofPreview } from '../types';
import { MapComponent } from '../components/MapComponent';
import { ProvenanceTag } from '../components/ProvenanceTag';
import { usePWA } from '../context/PWAContext';
import { fileToDataUrl, recordSubmittedIncidentNumber, saveOfflineDraft } from '../services/offlineDrafts';
import { compressImageForUpload } from '../utils/imageCompression';

export const ReportSubmission: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { isOnline, refreshDrafts } = usePWA();
  const preferredMode = searchParams.get('mode');

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [imagePreviewUrl, setImagePreviewUrl] = useState<string | null>(null);
  const [captureMode, setCaptureMode] = useState<'camera' | 'gallery' | null>(null);

  const [analyzingMetadata, setAnalyzingMetadata] = useState(false);
  const [geoProofData, setGeoProofData] = useState<GeoProofPreview | null>(null);

  const [latitude, setLatitude] = useState<number | null>(null);
  const [longitude, setLongitude] = useState<number | null>(null);
  const [accuracy, setAccuracy] = useState<number | null>(null);
  const [locationSource, setLocationSource] = useState<string>('unknown');
  const [addressLabel, setAddressLabel] = useState<string>('');
  const [isManualPin, setIsManualPin] = useState(false);
  const [showMapAdjust, setShowMapAdjust] = useState(false);
  const [locatingGps, setLocatingGps] = useState(false);
  const [geoError, setGeoError] = useState<string | null>(null);

  const [description, setDescription] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('auto');
  const [submitting, setSubmitting] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [draftSavedNotice, setDraftSavedNotice] = useState<string | null>(null);
  const [submissionReceipt, setSubmissionReceipt] = useState<any | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const geoRequestIdRef = useRef(0);

  const compressLargeImageIfNeeded = async (file: File): Promise<File> => {
    // Keep smaller files untouched so embedded EXIF GPS bytes remain intact.
    if (file.size <= 3.2 * 1024 * 1024) return file;
    return new Promise((resolve) => {
      const img = new Image();
      const url = URL.createObjectURL(file);
      img.onload = () => {
        URL.revokeObjectURL(url);
        const maxDim = 1600;
        let { width, height } = img;
        if (width > maxDim || height > maxDim) {
          const scale = maxDim / Math.max(width, height);
          width = Math.round(width * scale);
          height = Math.round(height * scale);
        }
        const canvas = document.createElement('canvas');
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext('2d');
        if (!ctx) return resolve(file);
        ctx.drawImage(img, 0, 0, width, height);
        canvas.toBlob(
          (blob) => {
            if (!blob) return resolve(file);
            resolve(new File([blob], file.name.replace(/\.\w+$/, '.jpg'), { type: 'image/jpeg' }));
          },
          'image/jpeg',
          0.85
        );
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        resolve(file);
      };
      img.src = url;
    });
  };

  const handleFileChange = async (file: File, mode: 'gallery' | 'camera') => {
    setErrorMsg(null);
    setDraftSavedNotice(null);
    setGeoError(null);
    setCaptureMode(mode);
    setImagePreviewUrl(URL.createObjectURL(file));

    // Start browser GPS immediately for camera mode in parallel (no waiting on metadata round-trip)
    if (mode === 'camera') {
      requestBrowserLocation('device_gps_at_capture');
    }

    const prepared = await compressImageForUpload(file);
    setSelectedFile(prepared);

    if (!navigator.onLine) {
      if (mode !== 'camera') setLocationSource('unknown');
      return;
    }

    setAnalyzingMetadata(true);
    try {
      const preview = await api.precheckMetadata(prepared);
      setGeoProofData(preview);

      if (preview.exif_gps_found && preview.latitude && preview.longitude) {
        setLatitude(preview.latitude);
        setLongitude(preview.longitude);
        setLocationSource('photo_exif');
        setAddressLabel(preview.readable_address || 'Coordinates read from photo EXIF metadata');
      } else if (mode !== 'camera') {
        setLocationSource('unknown');
      }
    } catch {
      if (mode !== 'camera') setLocationSource('unknown');
    } finally {
      setAnalyzingMetadata(false);
    }
  };

  const requestBrowserLocation = (sourceType: 'device_gps_at_capture' | 'device_gps_at_submission') => {
    setGeoError(null);
    if (!window.isSecureContext) {
      setGeoError('Mobile browser GPS requires HTTPS. Use https://smvit-project.vercel.app or place a pin manually on the map.');
      setShowMapAdjust(true);
      return;
    }
    if (!navigator.geolocation) {
      setGeoError('Browser geolocation is unavailable on this device. Please select a location on the map.');
      setShowMapAdjust(true);
      return;
    }

    const reqId = ++geoRequestIdRef.current;
    setLocatingGps(true);
    let bestAccSeen = Infinity;
    let resolvedOnce = false;
    let fallbackStarted = false;

    const applyPosition = async (pos: GeolocationPosition) => {
      if (reqId !== geoRequestIdRef.current) return;
      const lat = pos.coords.latitude;
      const lon = pos.coords.longitude;
      const acc = pos.coords.accuracy;

      // Keep the sharpest fix if both network fallback and GPS hardware respond
      if (resolvedOnce && acc >= bestAccSeen) return;
      bestAccSeen = acc;
      resolvedOnce = true;

      setLatitude(lat);
      setLongitude(lon);
      setAccuracy(acc);
      setLocationSource(sourceType);
      setIsManualPin(false);
      setGeoError(null);
      setLocatingGps(false);

      if (navigator.onLine) {
        try {
          const rev = await api.reverseGeocode(lat, lon);
          if (reqId === geoRequestIdRef.current) {
            setAddressLabel(rev.readable_address);
          }
        } catch {
          if (reqId === geoRequestIdRef.current) {
            setAddressLabel(`${lat.toFixed(4)}°, ${lon.toFixed(4)}° (Bengaluru)`);
          }
        }
      } else {
        setAddressLabel(`${lat.toFixed(4)}°, ${lon.toFixed(4)}° (Offline GPS)`);
      }
    };

    const formatGeoError = (error: GeolocationPositionError) => {
      if (error.code === 1) {
        return 'Location permission denied. Enable Location access for this site in your phone browser settings, or place a pin manually on the map.';
      }
      if (error.code === 2) {
        return 'Phone location service is unavailable (make sure device GPS / Location toggle is turned ON), or place a pin manually on the map.';
      }
      return 'GPS satellite lock timed out (common indoors). Retry outdoors or place a pin manually on the map.';
    };

    const runNetworkFallback = () => {
      if (fallbackStarted || resolvedOnce || reqId !== geoRequestIdRef.current) return;
      fallbackStarted = true;
      navigator.geolocation.getCurrentPosition(
        applyPosition,
        (fallbackErr) => {
          if (reqId !== geoRequestIdRef.current || resolvedOnce) return;
          setLocatingGps(false);
          setGeoError(formatGeoError(fallbackErr));
          setShowMapAdjust(true);
        },
        { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 }
      );
    };

    // Kick off fast Wi-Fi/Cell network fallback after 2.5s if cold hardware GPS has not locked yet
    const fallbackTimer = window.setTimeout(runNetworkFallback, 2500);

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        window.clearTimeout(fallbackTimer);
        applyPosition(pos);
      },
      (error) => {
        window.clearTimeout(fallbackTimer);
        if (reqId !== geoRequestIdRef.current || resolvedOnce) return;
        if (error.code === 1) {
          // Permission denied immediately — don't retry network fallback
          setLocatingGps(false);
          setGeoError(formatGeoError(error));
          setShowMapAdjust(true);
        } else {
          runNetworkFallback();
        }
      },
      { enableHighAccuracy: true, timeout: 9000, maximumAge: 60000 }
    );
  };

  const handleMapPinSelected = async (lat: number, lon: number) => {
    setLatitude(lat);
    setLongitude(lon);
    setAccuracy(15.0);
    setLocationSource('manual_map_pin');
    setIsManualPin(true);
    setGeoError(null);

    if (navigator.onLine) {
      try {
        const rev = await api.reverseGeocode(lat, lon);
        setAddressLabel(rev.readable_address);
      } catch {
        setAddressLabel(`${lat.toFixed(4)}°, ${lon.toFixed(4)}°`);
      }
    } else {
      setAddressLabel(`${lat.toFixed(4)}°, ${lon.toFixed(4)}°`);
    }
  };

  const handleSaveOfflineDraft = async () => {
    if (!selectedFile) return;
    setSavingDraft(true);
    setErrorMsg(null);
    try {
      const dataUrl = await fileToDataUrl(selectedFile);
      await saveOfflineDraft({
        fileName: selectedFile.name,
        mimeType: selectedFile.type || 'image/jpeg',
        imageDataUrl: dataUrl,
        captureMode: captureMode || 'gallery',
        description,
        latitude,
        longitude,
        accuracy,
        locationSource,
        isManualPin,
        addressLabel
      });
      await refreshDrafts();
      setDraftSavedNotice('Report saved locally as an offline draft. It will upload from "My Reports" when connected.');
    } catch (err: any) {
      setErrorMsg(err.message || 'Could not save offline draft.');
    } finally {
      setSavingDraft(false);
    }
  };

  const handleSubmitReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;

    if (!navigator.onLine) {
      await handleSaveOfflineDraft();
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const formData = new FormData();
      formData.append('image', selectedFile);
      formData.append('capture_mode', captureMode || 'gallery');
      if (selectedCategory && selectedCategory !== 'auto') {
        formData.append('selected_category', selectedCategory);
      }
      if (description) formData.append('description', description);

      if (isManualPin && latitude && longitude) {
        formData.append('user_selected_latitude', latitude.toString());
        formData.append('user_selected_longitude', longitude.toString());
      } else if (latitude && longitude) {
        formData.append('device_latitude', latitude.toString());
        formData.append('device_longitude', longitude.toString());
        if (accuracy) formData.append('device_accuracy_m', accuracy.toString());
      }

      const receipt = await api.submitReport(formData);
      if (receipt?.incident_number) {
        recordSubmittedIncidentNumber(receipt.incident_number);
      }
      setSubmissionReceipt(receipt);
    } catch (err: any) {
      setErrorMsg(`Report submission failed: ${err.message}. You can save it as an offline draft below.`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleReset = () => {
    geoRequestIdRef.current += 1;
    setLocatingGps(false);
    setSelectedFile(null);
    setImagePreviewUrl(null);
    setCaptureMode(null);
    setLatitude(null);
    setLongitude(null);
    setAccuracy(null);
    setLocationSource('unknown');
    setAddressLabel('');
    setGeoProofData(null);
    setSubmissionReceipt(null);
    setDescription('');
    setSelectedCategory('auto');
    setIsManualPin(false);
    setShowMapAdjust(false);
    setErrorMsg(null);
    setGeoError(null);
    setDraftSavedNotice(null);
  };

  if (submissionReceipt) {
    return (
      <div className="max-w-xl mx-auto p-6 bg-white border border-[#DDE4EC] rounded-2xl shadow-sm space-y-5">
        <div className="text-center space-y-2">
          <div className="w-14 h-14 rounded-full bg-emerald-50 border border-emerald-200 flex items-center justify-center mx-auto text-[#39866A]">
            <CheckCircle2 className="w-8 h-8" />
          </div>
          <span className="text-xs uppercase font-bold text-[#167C80] tracking-wider block">
            Report Intake Confirmed
          </span>
          <h2 className="text-2xl font-bold text-[#263746]">
            Reference #{submissionReceipt.incident_number || submissionReceipt.report_number}
          </h2>
          <p className="text-xs text-[#5A6B7C]">
            Processed through GeoProof verification, pixel quality analysis, and duplicate screening.
          </p>
        </div>

        {submissionReceipt.annotated_asset_url && (
          <div className="rounded-xl overflow-hidden border border-[#DDE4EC] bg-[#F6F8FA] p-2.5">
            <span className="text-[11px] text-[#5A6B7C] uppercase tracking-wider block mb-2 font-semibold text-center">
              GeoProof Watermarked Derivative
            </span>
            <img
              src={submissionReceipt.annotated_asset_url}
              alt="Watermarked GeoProof"
              className="w-full max-h-64 object-contain rounded-lg mx-auto"
            />
          </div>
        )}

        <div className="bg-[#F6F8FA] p-4 rounded-xl border border-[#DDE4EC] text-xs space-y-2">
          <div className="flex justify-between gap-2">
            <span className="text-[#5A6B7C]">Detected Category:</span>
            <span className="text-[#263746] capitalize font-semibold">{submissionReceipt.category.replace(/_/g, ' ')}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[#5A6B7C]">Priority Score:</span>
            <span className="text-[#167C80] font-bold tabular-nums">{submissionReceipt.risk_score.toFixed(1)} / 100</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[#5A6B7C]">Location:</span>
            <span className="text-[#263746] font-medium text-right truncate max-w-[240px]">
              {submissionReceipt.readable_address || 'Location Pending'}
            </span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[#5A6B7C]">Provenance:</span>
            <span className="text-[#3979B7] font-medium">{submissionReceipt.location_source}</span>
          </div>
          <div className="flex justify-between gap-2">
            <span className="text-[#5A6B7C]">Original SHA-256:</span>
            <span className="font-mono text-[#5A6B7C] text-[11px] truncate max-w-[180px]">
              {submissionReceipt.sha256}
            </span>
          </div>
        </div>

        {submissionReceipt.duplicate_candidate_found && (
          <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-[#9A6700]">
            <strong>Possible Duplicate Flagged:</strong> Correlated with {submissionReceipt.duplicate_candidate_id} ({submissionReceipt.duplicate_reason}). An operator will review consolidation.
          </div>
        )}

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-1">
          <button
            onClick={() => navigate(`/incidents/${submissionReceipt.incident_id}`)}
            className="flex-1 py-2.5 px-4 rounded-lg bg-[#167C80] hover:bg-[#116265] text-white text-xs font-semibold transition flex items-center justify-center gap-1.5"
          >
            <span>Open Incident Dossier</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={handleReset}
            className="px-4 py-2.5 rounded-lg bg-[#F6F8FA] hover:bg-slate-200/60 text-[#263746] border border-[#DDE4EC] text-xs font-medium transition"
          >
            Submit Another Report
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto space-y-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-[#263746] tracking-tight">Report a Civic or Road Issue</h1>
        <p className="text-xs sm:text-sm text-[#5A6B7C] mt-1">
          Upload a photograph of any municipal issue—potholes, garbage dumping, water leaks, streetlights, or drainage—for AI diagnosis and action plan.
        </p>
      </div>

      {!isOnline && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-[#9A6700] flex items-center gap-2.5">
          <WifiOff className="w-4 h-4 text-[#D99A32] flex-shrink-0" />
          <span>
            You are offline. You can capture a photograph and save it locally as a draft to sync when connectivity returns.
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-xs text-[#DC4C4C] flex items-start gap-2">
          <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
          <span>{errorMsg}</span>
        </div>
      )}

      {draftSavedNotice && (
        <div className="p-4 rounded-xl bg-teal-50 border border-teal-200 text-xs text-[#167C80] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <span>{draftSavedNotice}</span>
          <div className="flex gap-2">
            <button
              onClick={() => navigate('/my-reports')}
              className="px-3 py-1.5 rounded-lg bg-[#167C80] text-white font-semibold"
            >
              View Drafts
            </button>
            <button
              onClick={handleReset}
              className="px-3 py-1.5 rounded-lg bg-white border border-teal-200 text-[#167C80] font-medium"
            >
              New Report
            </button>
          </div>
        </div>
      )}

      {!selectedFile ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <button
            type="button"
            onClick={() => cameraInputRef.current?.click()}
            className={`text-center p-7 rounded-2xl border bg-white hover:bg-[#F6F8FA] transition flex flex-col items-center justify-center shadow-sm ${
              preferredMode === 'camera' ? 'border-[#167C80] ring-2 ring-[#167C80]/20' : 'border-[#DDE4EC]'
            }`}
          >
            <div className="w-16 h-16 rounded-2xl bg-teal-50 border border-teal-200 flex items-center justify-center text-[#167C80] mb-4">
              <Camera className="w-8 h-8" />
            </div>
            <h3 className="text-base font-bold text-[#263746]">Take a Photo</h3>
            <p className="text-xs text-[#5A6B7C] mt-1 max-w-[220px]">
              Opens camera capture and requests current device GPS with accuracy metrics.
            </p>
            <input
              type="file"
              ref={cameraInputRef}
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && handleFileChange(e.target.files[0], 'camera')}
            />
          </button>

          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className={`text-center p-7 rounded-2xl border bg-white hover:bg-[#F6F8FA] transition flex flex-col items-center justify-center shadow-sm ${
              preferredMode === 'gallery' ? 'border-[#3979B7] ring-2 ring-[#3979B7]/20' : 'border-[#DDE4EC]'
            }`}
          >
            <div className="w-16 h-16 rounded-2xl bg-blue-50 border border-blue-200 flex items-center justify-center text-[#3979B7] mb-4">
              <Upload className="w-8 h-8" />
            </div>
            <h3 className="text-base font-bold text-[#263746]">Upload from Gallery</h3>
            <p className="text-xs text-[#5A6B7C] mt-1 max-w-[220px]">
              Preserves original bytes and extracts embedded EXIF GPS &amp; capture time if present.
            </p>
            <input
              type="file"
              ref={fileInputRef}
              accept="image/*"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && handleFileChange(e.target.files[0], 'gallery')}
            />
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmitReport} className="space-y-4">
          {/* Selected Photograph Preview */}
          <div className="bg-white rounded-xl border border-[#DDE4EC] overflow-hidden shadow-sm">
            <div className="p-3 border-b border-[#DDE4EC] flex items-center justify-between bg-[#F6F8FA]">
              <div className="flex items-center gap-2 text-xs text-[#263746]">
                <Camera className="w-4 h-4 text-[#167C80]" />
                <span className="font-semibold">Selected Photograph</span>
                <span className="text-[#5A6B7C]">({captureMode === 'camera' ? 'Camera' : 'Gallery'})</span>
              </div>
              <button
                type="button"
                onClick={handleReset}
                className="text-xs text-[#DC4C4C] hover:underline flex items-center gap-1 font-medium"
              >
                <X className="w-3.5 h-3.5" />
                <span>Replace</span>
              </button>
            </div>
            <div className="bg-slate-100 flex items-center justify-center p-3 max-h-[320px]">
              {imagePreviewUrl && (
                <img
                  src={imagePreviewUrl}
                  alt="Preview"
                  className="max-h-[290px] w-auto rounded-lg object-contain border border-[#DDE4EC]"
                />
              )}
            </div>
            {geoProofData?.is_road_infrastructure === false && selectedCategory === 'auto' && (
              <div className="p-3 bg-blue-50 border-t border-blue-200 text-xs text-[#263746] flex items-start gap-2.5">
                <Info className="w-4 h-4 text-[#3979B7] flex-shrink-0 mt-0.5" />
                <div className="space-y-0.5">
                  <p className="font-semibold">Non-Road Civic Scene Detected</p>
                  <p className="text-[#5A6B7C]">
                    Select the issue type below (e.g., <strong>Garbage / Waste</strong>, <strong>Water Leak</strong>, or <strong>Streetlight / Sign</strong>) or describe the problem so AI generates the right solution.
                  </p>
                </div>
              </div>
            )}
          </div>

          {/* GeoProof Location Provenance Card */}
          <div className="bg-white rounded-xl border border-[#DDE4EC] p-4 space-y-3 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <MapPin className="w-4 h-4 text-[#167C80]" />
                <h3 className="text-sm font-semibold text-[#263746]">Location Verification</h3>
              </div>
              {geoProofData && (
                <span className={`text-[11px] uppercase font-semibold px-2 py-0.5 rounded border ${
                  geoProofData.evidence_quality === 'high' ? 'bg-emerald-50 text-[#39866A] border-emerald-200' :
                  geoProofData.evidence_quality === 'medium' ? 'bg-amber-50 text-[#9A6700] border-amber-200' :
                  'bg-slate-100 text-[#5A6B7C] border-slate-200'
                }`}>
                  {geoProofData.evidence_quality} Metadata Quality
                </span>
              )}
            </div>

            {geoError && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-[#9A6700]">
                {geoError}
              </div>
            )}

            {analyzingMetadata ? (
              <div className="p-4 text-center text-xs text-[#5A6B7C] flex items-center justify-center gap-2">
                <div className="w-4 h-4 border-2 border-[#167C80] border-t-transparent rounded-full animate-spin" />
                <span>Inspecting EXIF metadata and address...</span>
              </div>
            ) : (
              <div className="space-y-3">
                {latitude && longitude ? (
                  <div className="p-3 bg-[#F6F8FA] rounded-lg border border-[#DDE4EC] space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[#5A6B7C] font-medium">Recorded Coordinates:</span>
                      <ProvenanceTag source={locationSource as any} accuracy_m={accuracy} />
                    </div>
                    <p className="text-sm font-semibold text-[#263746]">
                      {addressLabel || `${latitude.toFixed(5)}°, ${longitude.toFixed(5)}°`}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#5A6B7C] pt-1.5 border-t border-[#DDE4EC]">
                      <span className="font-mono">{latitude.toFixed(5)}° N, {longitude.toFixed(5)}° E</span>
                      <div className="flex items-center gap-3">
                        <button
                          type="button"
                          onClick={() => requestBrowserLocation('device_gps_at_submission')}
                          disabled={locatingGps}
                          className="text-[#3979B7] font-semibold hover:underline disabled:opacity-60"
                        >
                          {locatingGps ? 'Refreshing GPS...' : 'Refresh Device GPS'}
                        </button>
                        <button
                          type="button"
                          onClick={() => setShowMapAdjust(!showMapAdjust)}
                          className="text-[#167C80] font-semibold hover:underline"
                        >
                          {showMapAdjust ? 'Hide Map Picker' : 'Adjust Pin on Map'}
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="p-4 bg-amber-50/70 rounded-lg border border-amber-200 text-xs space-y-3">
                    <div className="flex items-start gap-2 text-[#9A6700]">
                      <Info className="w-4 h-4 flex-shrink-0 mt-0.5" />
                      <div>
                        <strong>Photo EXIF GPS Missing or Unavailable</strong>
                        <p className="mt-0.5">
                          You can share your current device location (recorded transparently as <em>Uploader location at submission</em>), drop a pin on the map, or submit with location pending.
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => requestBrowserLocation('device_gps_at_submission')}
                        disabled={locatingGps}
                        className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#167C80] hover:bg-[#116265] disabled:opacity-70 text-white text-xs font-semibold transition"
                      >
                        <Smartphone className="w-3.5 h-3.5" />
                        <span>{locatingGps ? 'Getting Device GPS...' : 'Use Current Device Location'}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowMapAdjust(true)}
                        className="px-3 py-2 rounded-lg bg-white hover:bg-slate-100 text-[#263746] border border-[#DDE4EC] text-xs font-medium transition"
                      >
                        Place Map Pin
                      </button>
                    </div>
                  </div>
                )}

                {showMapAdjust && (
                  <div className="space-y-2 pt-1">
                    <div className="flex items-center justify-between text-xs text-[#5A6B7C]">
                      <span>Tap the map to set defect location:</span>
                      <span className="font-mono text-[#167C80] text-[11px]">
                        {latitude && longitude ? `${latitude.toFixed(4)}, ${longitude.toFixed(4)}` : 'Tap to place pin'}
                      </span>
                    </div>
                    <div className="h-64 rounded-lg overflow-hidden">
                      <MapComponent
                        interactiveSelection={true}
                        onSelectLocation={handleMapPinSelected}
                        selectedLocation={latitude && longitude ? { lat: latitude, lon: longitude } : null}
                        center={latitude && longitude ? [latitude, longitude] : [12.9716, 77.5946]}
                        zoom={13}
                        height="100%"
                      />
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Civic Problem Category Selector */}
          <div className="bg-white rounded-xl border border-[#DDE4EC] p-4 space-y-2.5 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-[#263746]">Issue Category</label>
              <span className="text-[11px] text-[#5A6B7C]">Auto-detect or pick specific problem</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {[
                { id: 'auto', label: 'Auto-Detect (AI)' },
                { id: 'pothole', label: 'Pothole / Road' },
                { id: 'road_crack', label: 'Road Crack' },
                { id: 'garbage_dumping', label: 'Garbage / Waste' },
                { id: 'water_leak', label: 'Water Leak' },
                { id: 'streetlight_damage', label: 'Streetlight / Sign' },
                { id: 'drainage_defect', label: 'Drainage' },
                { id: 'other', label: 'Other Issue' },
              ].map((cat) => {
                const active = selectedCategory === cat.id;
                return (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setSelectedCategory(cat.id)}
                    className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border transition ${
                      active
                        ? 'bg-[#167C80] text-white border-[#167C80]'
                        : 'bg-[#F6F8FA] text-[#263746] border-[#DDE4EC] hover:bg-slate-100'
                    }`}
                  >
                    {cat.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Description */}
          <div className="bg-white rounded-xl border border-[#DDE4EC] p-4 space-y-2 shadow-sm">
            <label className="text-xs font-semibold text-[#263746] block">
              Issue Description &amp; Nearby Landmark (Optional)
            </label>
            <textarea
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="e.g. Overflowing garbage pile blocking footpath, burst water pipe near junction, broken streetlight, or deep pothole."
              className="w-full bg-[#F6F8FA] border border-[#DDE4EC] text-xs text-[#263746] rounded-lg p-3 focus:outline-none focus:border-[#167C80]"
            />
          </div>

          {/* Actions: Submit Online or Save Offline Draft */}
          <div className="flex flex-col sm:flex-row gap-2.5">
            <button
              type="submit"
              disabled={submitting || analyzingMetadata || savingDraft}
              className="flex-1 py-3 px-4 rounded-xl bg-[#167C80] hover:bg-[#116265] disabled:opacity-60 text-white font-semibold text-sm shadow-sm transition flex items-center justify-center gap-2"
            >
              {submitting ? (
                <>
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Processing GeoProof &amp; Defect Analysis...</span>
                </>
              ) : !isOnline ? (
                <>
                  <Save className="w-4 h-4" />
                  <span>Save Draft Offline</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="w-4 h-4" />
                  <span>Submit Civic Report</span>
                </>
              )}
            </button>

            {isOnline && (
              <button
                type="button"
                onClick={handleSaveOfflineDraft}
                disabled={submitting || savingDraft}
                className="px-4 py-3 rounded-xl bg-white hover:bg-[#F6F8FA] text-[#263746] border border-[#DDE4EC] text-xs font-semibold flex items-center justify-center gap-1.5 transition"
              >
                <Save className="w-4 h-4 text-[#5A6B7C]" />
                <span>Save Draft</span>
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  );
};
