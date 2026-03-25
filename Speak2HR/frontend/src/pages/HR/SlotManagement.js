import React, { useState, useEffect } from 'react';
import {
  Box,
  Grid,
  Card,
  CardContent,
  Typography,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  IconButton,
  Chip,
  Alert,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  CircularProgress,
} from '@mui/material';
import {
  Add,
  Delete,
  Edit,
  CalendarMonth,
  Schedule,
  Cancel,
} from '@mui/icons-material';
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider';
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import { TimePicker } from '@mui/x-date-pickers/TimePicker';
import { slotAPI } from '../../services/api';
import { useAuthStore } from '../../store/authStore';

function SlotManagement() {
  const { user } = useAuthStore();
  const [slots, setSlots] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [editingSlot, setEditingSlot] = useState(null);
  const [selectedSlot, setSelectedSlot] = useState(null);
  const [newSlot, setNewSlot] = useState({
    date: new Date(),
    time: new Date(),
    duration: 30,
  });
  const [success, setSuccess] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    fetchSlots();
  }, []);

  const fetchSlots = async () => {
    try {
      const response = await slotAPI.getAll();
      // Filter slots for this HR user
      const allSlots = response.data || [];
      const hrSlots = allSlots.filter(slot =>
        !slot.hrName || slot.hrName === 'HR Manager' || slot.hrEmail === user?.email
      );
      setSlots(hrSlots.length > 0 ? hrSlots : allSlots);
    } catch (err) {
      setError('Failed to fetch slots');
      console.error('Failed to fetch slots:', err);
    } finally {
      setLoading(false);
    }
  };

  const handleAddSlot = () => {
    setEditingSlot(null);
    setNewSlot({
      date: new Date(),
      time: new Date(),
      duration: 30,
    });
    setDialogOpen(true);
  };

  const handleEditSlot = (slot) => {
    setEditingSlot(slot);
    setNewSlot({
      date: new Date(slot.date),
      time: new Date(`2000-01-01 ${slot.time}`),
      duration: slot.duration || 30,
    });
    setDialogOpen(true);
  };

  const handleDeleteSlot = async (slotId) => {
    try {
      await slotAPI.delete(slotId);
      setSlots(slots.filter(s => s.id !== slotId));
      setSuccess('Slot deleted successfully');
      setTimeout(() => setSuccess(''), 3000);
    } catch (err) {
      setError('Failed to delete slot');
      console.error('Failed to delete slot:', err);
    }
  };

  const handleCancelBooking = (slot) => {
    setSelectedSlot(slot);
    setCancelDialogOpen(true);
  };

  const confirmCancelBooking = async () => {
    try {
      await slotAPI.cancelBooking(
        selectedSlot.id,
        selectedSlot.candidateId,
        selectedSlot.candidate,
        selectedSlot.candidateEmail
      );
      setSuccess('Booking cancelled successfully. Candidate has been notified.');
      setCancelDialogOpen(false);
      setSelectedSlot(null);
      fetchSlots();
      setTimeout(() => setSuccess(''), 5000);
    } catch (err) {
      setError('Failed to cancel booking');
      console.error('Failed to cancel booking:', err);
    }
  };

  const handleSaveSlot = async () => {
    const formattedDate = newSlot.date.toISOString().split('T')[0];
    const formattedTime = newSlot.time.toLocaleTimeString('en-US', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });

    try {
      if (editingSlot) {
        await slotAPI.update(editingSlot.id, {
          date: formattedDate,
          time: formattedTime,
          duration: newSlot.duration,
        });
        setSlots(slots.map(s =>
          s.id === editingSlot.id
            ? { ...s, date: formattedDate, time: formattedTime, duration: newSlot.duration }
            : s
        ));
        setSuccess('Slot updated successfully');
      } else {
        const response = await slotAPI.create({
          date: formattedDate,
          time: formattedTime,
          duration: newSlot.duration,
          hrName: user?.name || 'HR Manager',
          hrEmail: user?.email || '',
        });
        setSlots([...slots, response.data]);
        setSuccess('Slot created successfully');
      }

      setDialogOpen(false);
      setTimeout(() => setSuccess(''), 3000);
    } catch (err) {
      setError('Failed to save slot');
      console.error('Failed to save slot:', err);
    }
  };

  const formatDate = (dateStr) => {
    const date = new Date(dateStr);
    return date.toLocaleDateString('en-US', {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    });
  };

  const availableCount = slots.filter(s => s.status === 'available').length;
  const bookedCount = slots.filter(s => s.status === 'booked').length;

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '60vh' }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <LocalizationProvider dateAdapter={AdapterDateFns}>
      <Box>
        <Box sx={{ mb: 4, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Box>
            <Typography variant="h4" fontWeight={600}>
              Slot Management
            </Typography>
            <Typography variant="body1" color="text.secondary">
              Manage your interview availability
            </Typography>
          </Box>
          <Button
            variant="contained"
            startIcon={<Add />}
            onClick={handleAddSlot}
          >
            Add Slot
          </Button>
        </Box>

        {success && (
          <Alert severity="success" sx={{ mb: 3 }} onClose={() => setSuccess('')}>
            {success}
          </Alert>
        )}

        {error && (
          <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError('')}>
            {error}
          </Alert>
        )}

        {/* Stats */}
        <Grid container spacing={3} sx={{ mb: 4 }}>
          <Grid item xs={12} sm={6} md={3}>
            <Card>
              <CardContent>
                <Typography variant="h4" fontWeight={600} color="primary">
                  {slots.length}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  Total Slots
                </Typography>
              </CardContent>
            </Card>
          </Grid>
          <Grid item xs={12} sm={6} md={3}>
            <Card>
              <CardContent>
                <Typography variant="h4" fontWeight={600} color="success.main">
                  {availableCount}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  Available
                </Typography>
              </CardContent>
            </Card>
          </Grid>
          <Grid item xs={12} sm={6} md={3}>
            <Card>
              <CardContent>
                <Typography variant="h4" fontWeight={600} color="warning.main">
                  {bookedCount}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  Booked
                </Typography>
              </CardContent>
            </Card>
          </Grid>
        </Grid>

        {/* Slots Table */}
        <Card>
          <TableContainer>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>Date</TableCell>
                  <TableCell>Time</TableCell>
                  <TableCell>Duration</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Candidate</TableCell>
                  <TableCell align="center">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {slots.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} align="center">
                      <Typography color="text.secondary">No slots created yet</Typography>
                    </TableCell>
                  </TableRow>
                ) : (
                  slots.map((slot) => (
                    <TableRow key={slot.id}>
                      <TableCell>
                        <Box sx={{ display: 'flex', alignItems: 'center' }}>
                          <CalendarMonth sx={{ mr: 1, color: 'text.secondary', fontSize: 20 }} />
                          {formatDate(slot.date)}
                        </Box>
                      </TableCell>
                      <TableCell>
                        <Box sx={{ display: 'flex', alignItems: 'center' }}>
                          <Schedule sx={{ mr: 1, color: 'text.secondary', fontSize: 20 }} />
                          {slot.time}
                        </Box>
                      </TableCell>
                      <TableCell>{slot.duration} min</TableCell>
                      <TableCell>
                        <Chip
                          label={slot.status}
                          size="small"
                          color={slot.status === 'available' ? 'success' : 'warning'}
                        />
                      </TableCell>
                      <TableCell>
                        {slot.candidate || '-'}
                      </TableCell>
                      <TableCell align="center">
                        <IconButton
                          color="primary"
                          onClick={() => handleEditSlot(slot)}
                          disabled={slot.status === 'booked'}
                        >
                          <Edit />
                        </IconButton>
                        <IconButton
                          color="error"
                          onClick={() => handleDeleteSlot(slot.id)}
                          disabled={slot.status === 'booked'}
                        >
                          <Delete />
                        </IconButton>
                        {slot.status === 'booked' && (
                          <IconButton
                            color="warning"
                            onClick={() => handleCancelBooking(slot)}
                            title="Cancel booking in emergency"
                          >
                            <Cancel />
                          </IconButton>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </Card>

        {/* Add/Edit Dialog */}
        <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
          <DialogTitle>
            <Typography variant="h6" fontWeight={600}>
              {editingSlot ? 'Edit Slot' : 'Add New Slot'}
            </Typography>
          </DialogTitle>
          <DialogContent>
            <Box sx={{ pt: 2, display: 'flex', flexDirection: 'column', gap: 3 }}>
              <DatePicker
                label="Date"
                value={newSlot.date}
                onChange={(date) => setNewSlot({ ...newSlot, date })}
                slotProps={{ textField: { fullWidth: true } }}
              />

              <TimePicker
                label="Time"
                value={newSlot.time}
                onChange={(time) => setNewSlot({ ...newSlot, time })}
                slotProps={{ textField: { fullWidth: true } }}
              />

              <FormControl fullWidth>
                <InputLabel>Duration</InputLabel>
                <Select
                  value={newSlot.duration}
                  label="Duration"
                  onChange={(e) => setNewSlot({ ...newSlot, duration: e.target.value })}
                >
                  <MenuItem value={15}>15 minutes</MenuItem>
                  <MenuItem value={30}>30 minutes</MenuItem>
                  <MenuItem value={45}>45 minutes</MenuItem>
                  <MenuItem value={60}>60 minutes</MenuItem>
                </Select>
              </FormControl>
            </Box>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button variant="contained" onClick={handleSaveSlot}>
              {editingSlot ? 'Update' : 'Create'}
            </Button>
          </DialogActions>
        </Dialog>

        {/* Cancel Booking Dialog */}
        <Dialog open={cancelDialogOpen} onClose={() => setCancelDialogOpen(false)}>
          <DialogTitle>
            <Typography variant="h6" fontWeight={600} color="error">
              Cancel Booking (Emergency)
            </Typography>
          </DialogTitle>
          <DialogContent>
            {selectedSlot && (
              <Box sx={{ py: 2 }}>
                <Alert severity="warning" sx={{ mb: 2 }}>
                  This action will cancel the booked interview and notify the candidate. Use only in emergencies.
                </Alert>
                <Box sx={{ bgcolor: 'grey.100', p: 2, borderRadius: 1 }}>
                  <Typography variant="body2">
                    <strong>Date:</strong> {formatDate(selectedSlot.date)}
                  </Typography>
                  <Typography variant="body2">
                    <strong>Time:</strong> {selectedSlot.time}
                  </Typography>
                  <Typography variant="body2">
                    <strong>Candidate:</strong> {selectedSlot.candidate}
                  </Typography>
                </Box>
              </Box>
            )}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setCancelDialogOpen(false)}>Keep Booking</Button>
            <Button
              variant="contained"
              color="error"
              onClick={confirmCancelBooking}
            >
              Cancel Booking
            </Button>
          </DialogActions>
        </Dialog>
      </Box>
    </LocalizationProvider>
  );
}

export default SlotManagement;
